"""Ausführen: python -m unittest discover tests"""
import unittest
from collections import Counter
from datetime import date, timedelta

import test_app

from app.services.tag_service import suggest_tags

WEEK = date.today() - timedelta(days=date.today().weekday()) + timedelta(days=7)
PREFS = {'focus': {}, 'snacks': 0, 'lunch_categories': ['Hauptgericht'], 'snack_categories': ['Snack']}


class TagTest(unittest.TestCase):
    def test_suggestions(self):
        for name, ings, expected in (
            ('Kartoffelsuppe', ['Speck'], {'Suppe', 'Fleisch'}),
            ('Lachsnudeln', ['Lachsfilet', 'Nudeln'], {'Fisch', 'Nudeln'}),
            ('Linsencurry', ['Linsen', 'Currypaste'], {'Vegetarisch'}),
            ('Salat', ['Fleischtomate'], {'Vegetarisch'}),
            ('Polenta', ['Polenta'], {'Vegetarisch'}),
            ('Risotto', ['Hühnerbrühe'], set()),
            ('Pad Thai', ['Fischsauce'], set()),
            ('Leer', [], set()),
        ):
            self.assertEqual(suggest_tags(name, [(i, 'Sonstiges') for i in ings]), expected, name)
        self.assertEqual(suggest_tags('X', [('Dings', 'Fleisch & Fisch')]), {'Fleisch'})


class AutoWeekTest(unittest.TestCase):
    def setUp(self):
        test_app.AppTest.setUp(self)
        test_app.AppTest.setup_password(self)
        self.url = f'/api/auto-week/{WEEK}'

    def suggest(self, **options):
        r = self.c.post(self.url + '/suggest', json={**PREFS, **options})
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()

    def plan(self, day, slot, recipe_id, week=WEEK):
        self.c.put(f'/api/wochenplan/{week}/{day}/{slot}', json={'recipe_id': recipe_id})

    def recipe(self, name):
        return next(r['id'] for r in self.c.get('/api/recipes/all').get_json() if r['name'] == name)

    def test_focus_is_hit_without_repeats(self):
        for _ in range(15):
            d = self.suggest(focus={'Suppe': 1, 'Fleisch': 2, 'Fisch': 1}, snacks=2)
            lunches = [i for i in d['items'] if i['slot'] == 2]
            tags = Counter(t for i in lunches for t in i['recipe']['tags'])
            self.assertEqual((tags['Suppe'], tags['Fleisch'], tags['Fisch']), (1, 2, 1))
            self.assertEqual([i['day'] for i in lunches], list(range(7)))
            self.assertEqual(sum(i['kind'] == 'snack' for i in d['items']), 2)
            ids = [i['recipe']['id'] for i in d['items']]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertEqual((d['unmet'], d['empty_days']), ([], 0))

    def test_day_choices(self):
        ready = self.recipe('Tütengericht')
        d = self.suggest(days={'0': 'free', '1': ready, '2': ready}, snacks=7)
        by_day = {i['day']: i for i in d['items'] if i['slot'] == 2}
        self.assertNotIn(0, {i['day'] for i in d['items']})  # auch kein Snack
        self.assertEqual([by_day[1]['recipe']['id'], by_day[2]['recipe']['id']], [ready, ready])
        self.assertEqual({i['kind'] for d, i in by_day.items() if d > 2}, {'cook'})
        # Fertiggerichte kommen nie von selbst
        names = {i['recipe']['name'] for i in self.suggest(
            lunch_categories=['Fertiggericht'], snack_categories=['Fertiggericht'], snacks=7)['items']}
        self.assertFalse(names & {'Tütengericht', 'Tiefkühlgericht', 'Fertiggericht'})

    def test_planned_meals_count_and_stay(self):
        soup = self.recipe('Tomatensuppe')
        self.plan(3, 2, soup)
        d = self.suggest(focus={'Suppe': 1})
        self.assertNotIn(3, [i['day'] for i in d['items']])
        self.assertFalse(any('Suppe' in i['recipe']['tags'] for i in d['items']))

    def test_impossible_wishes_are_reported(self):
        d = self.suggest(focus={'Suppe': 7})
        self.assertEqual(d['unmet'], [{'tag': 'Suppe', 'missing': 2}])
        d = self.suggest(lunch_categories=[])  # nur die fünf Suppen
        self.assertEqual((len(d['items']), d['empty_days']), (5, 2))

    def test_recent_recipes_are_avoided(self):
        recipes = [r for r in self.c.get('/api/recipes/all').get_json() if r['category'] == 'Hauptgericht']
        recent = {r['id'] for r in recipes[:12]}
        for i, rid in enumerate(sorted(recent)):
            self.plan(i % 7, 2, rid, WEEK - timedelta(days=7))
        for _ in range(10):
            self.assertFalse(recent & {i['recipe']['id'] for i in self.suggest()['items']})

    def test_swap_keeps_focus(self):
        prefs = {**PREFS, 'focus': {'Suppe': 1}}
        seen = [self.recipe('Tomatensuppe')]
        for _ in range(4):
            r = self.c.post(self.url + '/swap', json={
                **prefs, 'kind': 'cook', 'recipe_id': seen[-1], 'exclude': seen}).get_json()['recipe']
            self.assertIn('Suppe', r['tags'])
            self.assertNotIn(r['id'], seen)
            seen.append(r['id'])
        r = self.c.post(self.url + '/swap', json={
            **prefs, 'kind': 'cook', 'recipe_id': seen[-1], 'exclude': seen}).get_json()
        self.assertIsNone(r['recipe'])
        # Einzige Suppe mit Fleisch: lieber eine andere Suppe als gar kein Ersatz
        both = self.recipe('Kartoffelsuppe mit Speck')
        r = self.c.post(self.url + '/swap', json={
            **PREFS, 'focus': {'Suppe': 1, 'Fleisch': 1}, 'kind': 'cook', 'recipe_id': both, 'exclude': []}).get_json()
        self.assertEqual(len(r['lost']), 1)
        self.assertTrue({'Suppe', 'Fleisch'} & set(r['recipe']['tags']))

    def test_apply_and_shopping_list(self):
        self.c.put('/api/settings', json={'family_size': 2.5})
        ready, other = self.recipe('Tiefkühlgericht'), self.recipe('Ratatouille')
        self.plan(1, 2, other)
        r = self.c.post(self.url + '/apply', json={'items': [
            {'day': 0, 'slot': 2, 'recipe_id': ready},
            {'day': 1, 'slot': 2, 'recipe_id': ready},
            {'day': 2, 'slot': 2, 'recipe_id': 99999}]}).get_json()
        self.assertEqual((r['added'], r['skipped']), (1, 2))
        self.c.post(f'/api/wochenplan/{WEEK}/to-shopping-list')
        item = next(i for i in self.c.get('/api/shopping-list').get_json()['ingredients']
                    if i['name'] == 'Tiefkühlgericht')
        self.assertEqual((item['amount'], item['shop_category']), (2.5, 'Tiefkühl'))

    def test_past_days_are_never_planned(self):
        past = WEEK - timedelta(days=14)
        url = f'/api/auto-week/{past}'
        self.assertEqual(self.c.post(url + '/suggest', json={**PREFS, 'snacks': 3}).get_json()['items'], [])
        r = self.c.post(url + '/apply', json={'items': [{'day': 0, 'slot': 2, 'recipe_id': 1}]})
        self.assertEqual(r.get_json()['added'], 0)

    def test_invalid_input(self):
        for path, body in (
            ('/suggest', []), ('/suggest', {**PREFS, 'focus': {'X': 1}}), ('/suggest', {**PREFS, 'snacks': 8}),
            ('/suggest', {**PREFS, 'days': {'9': 'cook'}}), ('/suggest', {**PREFS, 'days': {'0': 1}}),
            ('/suggest', {**PREFS, 'days': {'0': ['x']}}), ('/swap', PREFS),
            ('/apply', {}), ('/apply', {'items': [{'day': 0, 'slot': 9, 'recipe_id': 1}]}),
        ):
            self.assertEqual(self.c.post(self.url + path, json=body).status_code, 400, (path, body))
        self.assertEqual(self.c.get(f'/api/auto-week/{WEEK + timedelta(days=1)}').status_code, 400)

    def test_tags_are_stored_and_removed_with_recipe(self):
        rid = self.c.post('/api/recipe', json={'name': 'Nudelsuppe', 'ingredients': [
            {'name': 'Hackfleisch', 'amount': 1, 'unit': 'g'}]}).get_json()['id']
        tags = lambda: self.c.get(f'/api/recipe/{rid}').get_json()['tags']
        self.assertEqual(tags(), ['Suppe', 'Fleisch', 'Nudeln'])
        self.assertEqual(self.c.put(f'/api/recipe/{rid}/tags', json={'tags': ['Schnell']}).status_code, 200)
        self.assertEqual(tags(), ['Schnell'])
        self.assertEqual(self.c.put(f'/api/recipe/{rid}/tags', json={'tags': ['X']}).status_code, 400)
        self.c.delete(f'/api/recipe/{rid}')
        self.c.delete('/api/recipes/bin/empty')
        # SQLite vergibt die ID erneut, alte Merkmale dürfen nicht wieder auftauchen
        new = self.c.post('/api/recipe', json={'name': 'Neu', 'ingredients': [], 'tags': []}).get_json()['id']
        self.assertEqual(new, rid)
        self.assertEqual((tags(), self.c.get(f'/api/recipe/{rid}').get_json()['ingredients']), ([], []))

    def test_ready_meals_are_added_only_once(self):
        self.c.delete(f"/api/recipe/{self.recipe('Tütengericht')}")
        from app import create_app
        self.app = create_app(self.dir)
        self.c = self.app.test_client()
        test_app.AppTest.setup_password(self)
        self.c.post('/login', data={'password': 'geheim-1234'})
        names = [r['name'] for r in self.c.get('/api/recipes/all').get_json()]
        self.assertNotIn('Tütengericht', names)
        self.assertIn('Tiefkühlgericht', names)

    def test_old_backup_gets_tags_and_ready_meals(self):
        old = self.c.get('/daten/export/backup.json').get_json()
        old['recipes'] = [r for r in old['recipes'] if r['category'] != 'Fertiggericht']
        for r in old['recipes']:
            del r['tags']
        self.assertEqual(test_app.AppTest.restore(self, old).status_code, 200)
        d = self.c.get(f"/api/recipe/{self.recipe('Tomatensuppe')}").get_json()
        self.assertIn('Suppe', d['tags'])
        self.assertTrue(self.recipe('Tütengericht'))


if __name__ == '__main__':
    unittest.main()
