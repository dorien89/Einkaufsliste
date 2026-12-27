from app import db

# Merkmale, die als Wochen-Fokus wählbar sind
FOCUS_TAGS = ['Suppe', 'Fleisch', 'Fisch', 'Vegetarisch', 'Nudeln', 'Schnell']
# Tüten-, Tiefkühl- und andere Fertiggerichte: nur auf ausdrücklichen Wunsch eingeplant
READY_TAG = 'Fertiggericht'
ALL_TAGS = FOCUS_TAGS + [READY_TAG]


class RecipeTag(db.Model):
    __tablename__ = 'recipe_tags'

    recipe_id = db.Column(db.Integer, db.ForeignKey('recipes.id', ondelete='CASCADE'), primary_key=True)
    tag       = db.Column(db.String(50), primary_key=True)

    recipe = db.relationship('Recipe', backref=db.backref('tag_rows', cascade='all, delete-orphan'))


class AppValue(db.Model):
    """Einfacher Schlüssel-Wert-Speicher für App-Zustand (Werte als JSON)."""
    __tablename__ = 'app_values'

    key   = db.Column(db.String(50), primary_key=True)
    value = db.Column(db.Text, nullable=False)
