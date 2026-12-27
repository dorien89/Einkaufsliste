"""Merkmale von Rezepten: speichern, vorschlagen und einmalig einrichten."""
import json
import re

from app import db
from app.models.recipe import Category, Ingredient, Recipe, RecipeIngredient
from app.models.recipe_tag import ALL_TAGS, READY_TAG, AppValue, RecipeTag

_SOUP = re.compile(r'suppe|eintopf|minestrone|gazpacho|\bramen\b', re.I)
_NOODLES = re.compile(r'nudel|pasta|spag?h?etti|penne|lasagne|tagliatelle|makkaroni|maccheroni'
                      r'|fusilli|farfalle|linguine|spätzle|tortellini|ravioli', re.I)
_MEAT = re.compile(r'fleisch|hähnchen|hühnchen|huhn|\bpute|\bente\b|\brind|schwein|\bkalb|\blamm|speck'
                   r'|schinken|bacon|salami|chorizo|wurst|würst|\bhack', re.I)
_FISH = re.compile(r'fisch|lachs|garnele|forelle|kabeljau|hering|makrele|scampi|shrimp|muschel|sardelle', re.I)
# Zählt nicht als Fleisch- oder Fischgericht, ist aber auch nicht vegetarisch
_TRACES = re.compile(r'(hühner|rinder|fleisch|fisch)[\w-]*(brühe|fond|bouillon|soße|sauce)|gelatine', re.I)
_NOT_MEAT = re.compile(r'fleischtomate', re.I)

READY_MEALS = [('Tütengericht', 'Konserven & Fertiggerichte'),
               ('Tiefkühlgericht', 'Tiefkühl'),
               ('Fertiggericht', 'Konserven & Fertiggerichte')]


def suggest_tags(name, ingredients):
    """Merkmale aus Rezeptname und Zutaten [(Name, Supermarkt-Kategorie)] ableiten."""
    tags = set()
    if _SOUP.search(name):
        tags.add('Suppe')
    if _NOODLES.search(name) or any(_NOODLES.search(n) for n, _ in ingredients):
        tags.add('Nudeln')
    traces = False
    for ing, category in ingredients:
        if _NOT_MEAT.search(ing):
            continue
        if _TRACES.search(ing):
            traces = True
        elif _FISH.search(ing):
            tags.add('Fisch')
        elif _MEAT.search(ing) or category == 'Fleisch & Fisch':
            tags.add('Fleisch')
    if ingredients and not traces and not tags & {'Fleisch', 'Fisch'}:
        tags.add('Vegetarisch')
    return tags


def get_tags(recipe):
    present = {t.tag for t in recipe.tag_rows}
    return [t for t in ALL_TAGS if t in present]


def set_tags(recipe, tags):
    """Ohne Commit; unbekannte Merkmale werden ignoriert."""
    wanted = {t for t in ALL_TAGS if t in tags}
    current = {t.tag: t for t in recipe.tag_rows}
    for tag, row in current.items():
        if tag not in wanted:
            recipe.tag_rows.remove(row)
    for tag in wanted - set(current):
        recipe.tag_rows.append(RecipeTag(tag=tag))


def set_suggested_tags(recipe):
    db.session.flush()
    rows = db.session.query(Ingredient.name, Ingredient.shop_category).join(
        RecipeIngredient, RecipeIngredient.ingredient_id == Ingredient.id
    ).filter(RecipeIngredient.recipe_id == recipe.id).all()
    set_tags(recipe, suggest_tags(recipe.name, [tuple(r) for r in rows]))


def add_ready_meals():
    if not Category.query.filter_by(name=READY_TAG).first():
        db.session.add(Category(name=READY_TAG))
    for name, shop_category in READY_MEALS:
        recipe = Recipe.query.filter_by(name=name, deleted_at=None).first()
        if not recipe:
            ingredient = Ingredient.query.filter_by(name=name).first()
            if not ingredient:
                ingredient = Ingredient(name=name, default_unit='Portion', shop_category=shop_category)
                db.session.add(ingredient)
            recipe = Recipe(name=name, category=READY_TAG)
            db.session.add(recipe)
            db.session.flush()
            db.session.add(RecipeIngredient(recipe_id=recipe.id, ingredient_id=ingredient.id,
                                            amount=1, unit='Portion', sort_order=0))
        set_tags(recipe, [READY_TAG])


def get_value(key, default=None):
    row = db.session.get(AppValue, key)
    return json.loads(row.value) if row else default


def set_value(key, value):
    db.session.merge(AppValue(key=key, value=json.dumps(value, ensure_ascii=False)))


def setup_once():
    """Beim ersten Start mit dieser Version: Merkmale vorschlagen, Fertiggerichte anlegen."""
    if get_value('tags_ready'):
        return
    for recipe in Recipe.query.all():
        set_suggested_tags(recipe)
    add_ready_meals()
    set_value('tags_ready', True)
    db.session.commit()
