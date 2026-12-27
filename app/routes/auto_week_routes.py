from datetime import date, timedelta

from flask import Blueprint, jsonify, request

from app import db
from app.models.recipe import Recipe
from app.models.recipe_tag import FOCUS_TAGS, READY_TAG, RecipeTag
from app.models.settings import Settings
from app.models.week_plan import WeekPlan
from app.services import auto_week
from app.services.auto_week import DINNER, LUNCH, InvalidOptions
from app.services.tag_service import set_value

bp = Blueprint('auto_week', __name__, url_prefix='/api/auto-week')


@bp.errorhandler(InvalidOptions)
def invalid_options(e):
    db.session.rollback()
    return jsonify({'error': str(e)}), 400


def _start(week_start):
    try:
        start = date.fromisoformat(week_start)
    except ValueError:
        raise InvalidOptions('Ungültiges Datum')
    if start.weekday() != 0:
        raise InvalidOptions('Die Woche muss montags beginnen')
    return start


def _body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise InvalidOptions('Ungültige Anfrage')
    return data


def _is_id(value):
    return isinstance(value, int) and not isinstance(value, bool)


@bp.route('/<week_start>', methods=['GET'])
def options(week_start):
    start = _start(week_start)
    entries = WeekPlan.query.filter(WeekPlan.week_start == start, WeekPlan.recipe_id.isnot(None)).all()
    names = {r.id: r.name for r in Recipe.query.all()}

    def planned(day, slot):
        return [names.get(e.recipe_id, '?') for e in entries if (e.day_index, e.slot_index) == (day, slot)]

    ready = Recipe.query.join(RecipeTag).filter(
        RecipeTag.tag == READY_TAG, Recipe.deleted_at == None).order_by(Recipe.name).all()
    return jsonify({
        'focus_tags': FOCUS_TAGS,
        'categories': auto_week.recipe_categories(),
        'prefs': auto_week.load_prefs(),
        'ready_meals': [{'id': r.id, 'name': r.name} for r in ready],
        'days': [{'day': d, 'past': start + timedelta(days=d) < date.today(), 'lunch': planned(d, LUNCH)}
                 for d in range(7)],
    })


@bp.route('/<week_start>/suggest', methods=['POST'])
def suggest(week_start):
    start, data = _start(week_start), _body()
    prefs = auto_week.parse_prefs(data)
    raw = data.get('days', {})
    if not isinstance(raw, dict) or any(
            k not in '0123456' or len(k) != 1 or not (v in ('cook', 'free') or _is_id(v))
            for k, v in raw.items()):
        raise InvalidOptions('Ungültige Vorgabe für einen Tag')
    result = auto_week.suggest(start, {int(k): v for k, v in raw.items()}, prefs)
    set_value('auto_week', prefs)
    db.session.commit()
    return jsonify(result)


@bp.route('/<week_start>/swap', methods=['POST'])
def swap(week_start):
    start, data = _start(week_start), _body()
    exclude = data.get('exclude', [])
    if data.get('kind') not in ('cook', 'snack') or not _is_id(data.get('recipe_id')) \
            or not isinstance(exclude, list) or not all(_is_id(i) for i in exclude):
        raise InvalidOptions('Ungültige Anfrage')
    recipe, lost = auto_week.swap(start, auto_week.parse_prefs(data), data['kind'], data['recipe_id'], exclude)
    return jsonify({'recipe': recipe, 'lost': lost})


@bp.route('/<week_start>/apply', methods=['POST'])
def apply(week_start):
    """Vorschau übernehmen. Inzwischen belegte Mahlzeiten bleiben unangetastet."""
    start, data = _start(week_start), _body()
    items = data.get('items')
    if not isinstance(items, list) or not items:
        raise InvalidOptions('Nichts zu übernehmen')
    servings = max(0.5, round(Settings.get().family_size, 1))
    filled = {(e.day_index, e.slot_index) for e in WeekPlan.query.filter(
        WeekPlan.week_start == start, WeekPlan.recipe_id.isnot(None))}
    active = {r.id for r in Recipe.query.filter(Recipe.deleted_at == None)}
    added = 0
    for item in items:
        if not isinstance(item, dict) or not all(_is_id(item.get(k)) for k in ('day', 'slot', 'recipe_id')) \
                or not 0 <= item['day'] <= 6 or item['slot'] not in (LUNCH, DINNER):
            raise InvalidOptions('Ungültiger Eintrag')
        key = (item['day'], item['slot'])
        if key in filled or item['recipe_id'] not in active or start + timedelta(days=item['day']) < date.today():
            continue
        filled.add(key)
        db.session.add(WeekPlan(week_start=start, day_index=item['day'], slot_index=item['slot'],
                                recipe_id=item['recipe_id'], servings=servings))
        added += 1
    db.session.commit()
    return jsonify({'success': True, 'added': added, 'skipped': len(items) - added})
