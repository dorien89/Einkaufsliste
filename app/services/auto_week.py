"""Auto-Woche: schlägt Rezepte für freie Mahlzeiten vor, ohne etwas zu speichern."""
import random
from datetime import date, timedelta

from app.models.recipe import Recipe
from app.models.recipe_tag import FOCUS_TAGS, READY_TAG
from app.models.week_plan import WeekPlan
from app.services.tag_service import get_tags, get_value

LUNCH, DINNER = 2, 4
RECENT_DAYS = 14   # so lange wird ein Rezept nach Möglichkeit nicht wiederholt
ATTEMPTS = 30      # Zufallsversuche, um alle Wünsche unterzubringen


class InvalidOptions(ValueError):
    pass


def _active_recipes():
    return Recipe.query.filter(Recipe.deleted_at == None).order_by(Recipe.name).all()


def recipe_categories():
    return sorted({r.category or '' for r in _active_recipes() if READY_TAG not in get_tags(r)})


def load_prefs():
    prefs = {'focus': {}, 'snacks': 2, 'lunch_categories': ['Hauptgericht'], 'snack_categories': ['Snack']}
    prefs.update(get_value('auto_week', {}))
    # Umbenannte oder gelöschte Kategorien vergessen
    known = recipe_categories()
    for key in ('lunch_categories', 'snack_categories'):
        prefs[key] = [c for c in prefs[key] if c in known]
    return prefs


def parse_prefs(data):
    def count(value):
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 7:
            raise InvalidOptions('Anzahl muss zwischen 0 und 7 liegen')
        return value

    def names(value):
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise InvalidOptions('Ungültige Kategorien')
        return value

    focus = data.get('focus', {})
    if not isinstance(focus, dict) or any(t not in FOCUS_TAGS for t in focus):
        raise InvalidOptions('Ungültiger Fokus')
    return {
        'focus': {t: count(n) for t, n in focus.items() if count(n)},
        'snacks': count(data.get('snacks', 0)),
        'lunch_categories': names(data.get('lunch_categories', [])),
        'snack_categories': names(data.get('snack_categories', [])),
    }


class _Pool:
    """Kandidaten für eine Woche, mit Merkmalen und Abstand zur letzten Planung."""

    def __init__(self, start, prefs):
        self.start = start
        self.focus = prefs['focus']
        recipes = _active_recipes()
        self.tags = {r.id: set(get_tags(r)) for r in recipes}
        self.recipes = {r.id: r for r in recipes}
        self.week = WeekPlan.query.filter(WeekPlan.week_start == start, WeekPlan.recipe_id.isnot(None)).all()
        self.used = {e.recipe_id for e in self.week}

        self.distance = {}  # Tage zwischen dieser Woche und der nächstgelegenen anderen Planung
        for e in WeekPlan.query.filter(WeekPlan.week_start != start, WeekPlan.recipe_id.isnot(None)):
            day = e.week_start + timedelta(days=e.day_index)
            gap = (start - day).days if day < start else (day - start).days - 6
            self.distance[e.recipe_id] = min(gap, self.distance.get(e.recipe_id, gap))

        cookable = [r for r in recipes if READY_TAG not in self.tags[r.id]]
        # Suppen gehören unabhängig von ihrer Kategorie (oft "Vorspeise") zum Mittagessen
        self.lunch = [r.id for r in cookable
                      if (r.category or '') in prefs['lunch_categories'] or 'Suppe' in self.tags[r.id]]
        self.snacks = [r.id for r in cookable if (r.category or '') in prefs['snack_categories']]

    def age_key(self, rid):
        """Klein = bevorzugt. Kürzlich Geplantes zuletzt, sonst Zufall mit Vorrang für Älteres."""
        gap = self.distance.get(rid, 90)
        if gap <= RECENT_DAYS:
            return (1, -gap)
        return (0, -random.random() * min(gap, 90))

    def matches(self, rid):
        return {t for t in self.focus if t in self.tags[rid]}

    def as_dict(self, rid):
        return {'id': rid, 'name': self.recipes[rid].name,
                'tags': [t for t in FOCUS_TAGS if t in self.tags[rid]]}


def _pick_lunches(pool, count, need):
    """Bis zu `count` Rezepte wählen, die `need` {Merkmal: Anzahl} möglichst genau treffen."""
    need = dict(need)
    free = [r for r in pool.lunch if r not in pool.used]
    picked = []

    def overshoot(rid):
        return sum(1 for t in pool.matches(rid) if need[t] <= 0)

    def take(rid):
        free.remove(rid)
        picked.append(rid)
        for t in pool.matches(rid):
            need[t] -= 1

    while len(picked) < count and free:
        # Seltenstes offenes Merkmal zuerst, damit dafür noch Rezepte übrig sind
        options = {t: [r for r in free if t in pool.tags[r]] for t, n in need.items() if n > 0}
        options = {t: rs for t, rs in options.items() if rs}
        if options:
            candidates = min(options.values(), key=lambda rs: (len(rs), random.random()))
            tight = sum(n for n in need.values() if n > 0) > count - len(picked)
            take(min(candidates, key=lambda r: (
                -sum(1 for t in pool.matches(r) if need[t] > 0) if tight else 0,
                overshoot(r), pool.age_key(r))))
        else:
            take(min(free, key=lambda r: (overshoot(r), pool.age_key(r))))
    missing = sum(n for n in need.values() if n > 0)
    excess = sum(-n for n in need.values() if n < 0)
    return picked, need, (missing, excess)


def suggest(start, days, prefs):
    """`days`: {Tag 0-6: 'cook' | 'free' | Rezept-ID eines Fertiggerichts}"""
    today = date.today()
    pool = _Pool(start, prefs)
    filled = {(e.day_index, e.slot_index) for e in pool.week}
    open_days = [d for d in range(7) if start + timedelta(days=d) >= today]

    items, cook_days = [], []
    for day in open_days:
        choice = days.get(day, 'cook')
        if (day, LUNCH) in filled or choice == 'free':
            continue
        if choice == 'cook':
            cook_days.append(day)
        elif READY_TAG in pool.tags.get(choice, ()):
            items.append({'day': day, 'slot': LUNCH, 'kind': 'ready', 'recipe': pool.as_dict(choice)})
        else:
            raise InvalidOptions('Ungültige Vorgabe für einen Tag')

    # Bereits geplante Mittagessen zählen für den Fokus mit
    need = dict(prefs['focus'])
    for e in pool.week:
        if e.slot_index == LUNCH and e.recipe_id in pool.tags:
            for t in pool.matches(e.recipe_id):
                need[t] -= 1

    best = None
    for _ in range(ATTEMPTS):
        result = _pick_lunches(pool, len(cook_days), need)
        if best is None or result[2] < best[2]:
            best = result
        if best[2] == (0, 0):
            break
    lunches, rest, _ = best
    random.shuffle(lunches)
    # Reichen die Rezepte nicht, bleiben zufällige Tage frei
    for day, rid in zip(sorted(random.sample(cook_days, len(lunches))), lunches):
        items.append({'day': day, 'slot': LUNCH, 'kind': 'cook', 'recipe': pool.as_dict(rid)})

    planned_snacks = sum(1 for e in pool.week if e.slot_index == DINNER and e.recipe_id in pool.snacks)
    evenings = [d for d in open_days if (d, DINNER) not in filled and days.get(d) != 'free']
    snacks = sorted((r for r in pool.snacks if r not in pool.used and r not in lunches), key=pool.age_key)
    amount = min(max(0, prefs['snacks'] - planned_snacks), len(evenings), len(snacks))
    for day, rid in zip(random.sample(evenings, amount), snacks):
        items.append({'day': day, 'slot': DINNER, 'kind': 'snack', 'recipe': pool.as_dict(rid)})

    items.sort(key=lambda i: (i['day'], i['slot']))
    return {
        'items': items,
        'unmet': [{'tag': t, 'missing': n} for t, n in rest.items() if n > 0],
        'empty_days': len(cook_days) - len(lunches),
    }


def swap(start, prefs, kind, recipe_id, exclude):
    """Ersatz für einen Vorschlag: (Rezept oder None, verlorene Fokus-Merkmale).

    Erfüllte das alte Rezept mehrere Merkmale und gibt es kein gleichwertiges,
    genügt eines, das wenigstens einen Teil davon abdeckt."""
    pool = _Pool(start, prefs)
    keep = pool.matches(recipe_id) if recipe_id in pool.tags and kind == 'cook' else set()
    blocked = pool.used | set(exclude) | {recipe_id}
    candidates = [r for r in (pool.snacks if kind == 'snack' else pool.lunch)
                  if r not in blocked and (not keep or keep & pool.tags[r])]
    if not candidates:
        return None, []
    extra = (lambda r: len(pool.matches(r) - keep)) if kind == 'cook' else (lambda r: 0)
    best = min(candidates, key=lambda r: (len(keep - pool.tags[r]), extra(r), pool.age_key(r)))
    return pool.as_dict(best), [t for t in FOCUS_TAGS if t in keep - pool.tags[best]]
