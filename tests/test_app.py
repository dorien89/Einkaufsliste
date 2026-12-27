"""Ausführen: python -m unittest discover tests"""
import io
import json
import os
import stat
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import populate_db
from app import auth, create_app

PW = 'geheim-1234'


class AppTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        # Beispieldaten in die Testdatenbank schreiben, nicht in die echte
        original = populate_db.DB_PATH
        populate_db.DB_PATH = os.path.join(self.dir, 'einkaufsliste.db')
        self.addCleanup(setattr, populate_db, 'DB_PATH', original)
        auth._failures.clear()
        self.app = create_app(self.dir)
        self.c = self.app.test_client()

    def setup_password(self):
        return self.c.post('/setup', data={'password': PW, 'repeat': PW})

    def restore(self, payload):
        return self.c.post('/daten/import', data={
            'file': (io.BytesIO(json.dumps(payload).encode()), 'b.json')})

    def test_everything_requires_login(self):
        self.assertEqual(self.c.get('/').location, '/setup')
        self.setup_password()
        anon = self.app.test_client()
        for rule in self.app.url_map.iter_rules():
            if rule.endpoint in auth.PUBLIC_ENDPOINTS:
                continue
            url = rule.rule
            for arg in rule.arguments:
                url = url.replace(f'<int:{arg}>', '1').replace(f'<{arg}>', '2026-01-05')
            for method in rule.methods - {'OPTIONS', 'HEAD'}:
                r = anon.open(url, method=method)
                self.assertIn(r.status_code, (302, 401), (method, url))
                if r.status_code == 302:
                    self.assertTrue(r.location.startswith('/login'), url)

    def test_login_logout_and_redirect(self):
        self.assertEqual(self.c.post('/setup', data={'password': 'kurz', 'repeat': 'kurz'}).status_code, 400)
        self.setup_password()
        self.assertEqual(self.c.get('/').status_code, 200)
        self.assertEqual(self.c.post('/setup', data={'password': 'x' * 9, 'repeat': 'x' * 9}).location, '/login')
        self.c.post('/logout')
        self.assertEqual(self.c.get('/daten/').status_code, 302)
        self.assertEqual(self.c.post('/login?next=/daten/', data={'password': PW}).location, '/daten/')
        for evil in ('//evil.test', 'https://evil.test', '/\\evil.test', '/%09/evil.test'):
            r = self.c.post(f'/login?next={evil}', data={'password': PW})
            self.assertEqual(r.location, '/', evil)

    def test_lockout(self):
        self.setup_password()
        anon = self.app.test_client()
        for _ in range(auth.MAX_FAILURES):
            self.assertEqual(anon.post('/login', data={'password': 'falsch'}).status_code, 401)
        self.assertEqual(anon.post('/login', data={'password': PW}).status_code, 429)

    def test_password_change_logs_out_other_devices(self):
        self.setup_password()
        other = self.app.test_client()
        other.post('/login', data={'password': PW})
        self.assertEqual(other.get('/api/settings').status_code, 200)
        body = {'current': 'falsch', 'password': 'neues-passwort', 'repeat': 'neues-passwort'}
        self.assertEqual(self.c.post('/api/auth/password', json=body).status_code, 403)
        body['current'] = PW
        self.assertEqual(self.c.post('/api/auth/password', json=body).status_code, 200)
        self.assertEqual(self.c.get('/api/settings').status_code, 200)
        self.assertEqual(other.get('/api/settings').status_code, 401)

    @unittest.skipIf(os.name == 'nt', 'POSIX-Dateirechte')
    def test_secret_files_are_private(self):
        self.setup_password()
        self.c.post('/api/bring/config', json={'email': 'a@b.test', 'password': 'x'})
        for name in ('secret.key', 'auth.json', 'bring_config.json'):
            mode = stat.S_IMODE(os.stat(os.path.join(self.dir, name)).st_mode)
            self.assertEqual(mode, 0o600, name)

    def test_backup_roundtrip(self):
        self.setup_password()
        self.c.post('/api/shopping-list/manual', json={'name': 'Klopapier', 'amount': 2, 'unit': 'Pack'})
        self.c.put('/api/shopping-list/checks', json={'key': 'Klopapier::Pack', 'checked': True})
        lidl = self.c.get('/api/stores').get_json()[1]
        self.c.put(f"/api/stores/{lidl['id']}", json={'categories': lidl['categories'][::-1]})
        self.c.put('/api/settings', json={'family_size': 2.5})
        recipes = self.c.get('/api/recipes/all').get_json()
        self.c.delete(f"/api/recipe/{recipes[0]['id']}")
        # Zutaten in anderer Reihenfolge als ihre IDs
        self.restore([{'name': 'Reihenfolge', 'ingredients': [
            {'name': n, 'amount': 1, 'unit': 'g'} for n in ('Zucker', 'Pasta', 'Milch')]}])
        self.c.put('/api/wochenplan/2026-01-05/0/0', json={'recipe_id': recipes[1]['id']})

        before = self.c.get('/daten/export/backup.json').get_json()
        self.assertEqual([m['name'] for m in before['manual_items']], ['Klopapier'])
        self.assertEqual(before['checked_items'], ['Klopapier::Pack'])
        self.assertEqual(len(before['deleted_recipes']), 1)
        self.assertEqual(len(before['week_plan']), 1)

        self.c.post('/api/shopping-list/manual', json={'name': 'Falsch'})
        self.c.put('/api/settings', json={'family_size': 1})
        self.c.put(f"/api/stores/{lidl['id']}", json={'categories': None})
        self.assertEqual(self.restore(before).status_code, 200)
        after = self.c.get('/daten/export/backup.json').get_json()
        before.pop('exported_at'), after.pop('exported_at')
        self.assertEqual(before, after)

    def test_old_backup_keeps_manual_items(self):
        self.setup_password()
        self.c.post('/api/shopping-list/manual', json={'name': 'Klopapier'})
        old = self.c.get('/daten/export/backup.json').get_json()
        for key in ('manual_items', 'checked_items', 'stores', 'deleted_recipes', 'settings'):
            del old[key]
        self.assertEqual(self.restore(old).status_code, 200)
        now = self.c.get('/daten/export/backup.json').get_json()
        self.assertEqual([m['name'] for m in now['manual_items']], ['Klopapier'])


    def checked(self, client=None):
        return (client or self.c).get('/api/shopping-list').get_json()['checked']

    def check(self, key, checked=True):
        return self.c.put('/api/shopping-list/checks', json={'key': key, 'checked': checked})

    def test_checks_are_shared(self):
        self.setup_password()
        other = self.app.test_client()
        other.post('/login', data={'password': PW})
        self.assertEqual(self.check('Milch::ml').status_code, 200)
        self.assertEqual(self.check('Milch::ml').status_code, 200)  # doppelt ist ok
        self.assertEqual(self.checked(other), ['Milch::ml'])
        self.check('Milch::ml', False)
        self.assertEqual(self.checked(other), [])
        for bad in ({}, [], {'key': '', 'checked': True}, {'key': 'x', 'checked': 'ja'}):
            self.assertEqual(self.c.put('/api/shopping-list/checks', json=bad).status_code, 400)

    def test_checks_are_cleared(self):
        self.setup_password()
        for method, url in (('DELETE', '/api/shopping-list/checks'),
                            ('POST', '/api/shopping-list/mark-bought'),
                            ('POST', '/api/admin/shopping-list/clear')):
            self.check('Milch::ml')
            self.assertEqual(self.c.open(url, method=method).status_code, 200)
            self.assertEqual(self.checked(), [], url)

    def test_checks_of_removed_items_are_dropped(self):
        self.setup_password()
        self.c.post('/api/shopping-list/manual', json={'name': 'Klopapier'})
        self.check('Klopapier::')
        self.check('Weg::g')
        self.assertEqual(self.c.get('/shopping-list/').status_code, 200)
        self.assertEqual(self.checked(), ['Klopapier::'])


    def test_store_order(self):
        self.setup_password()
        edeka, lidl = self.c.get('/api/stores').get_json()
        self.assertEqual((edeka['name'], lidl['name']), ('Edeka', 'Lidl'))
        default = lidl['categories']
        url = f"/api/stores/{lidl['id']}"
        self.assertEqual(self.c.put(url, json={'categories': default[::-1]}).status_code, 200)
        stores = self.c.get('/api/shopping-list').get_json()['stores']
        self.assertEqual([s['categories'] for s in stores], [default, default[::-1]])
        for bad in ({}, [], {'categories': default[1:]}, {'categories': default + default[:1]},
                    {'categories': 'x'}, {'categories': [1] * 10}):
            self.assertEqual(self.c.put(url, json=bad).status_code, 400)
        self.assertEqual(self.c.put('/api/stores/99', json={'categories': None}).status_code, 404)
        self.c.put(url, json={'categories': None})
        self.assertEqual(self.c.get('/api/stores').get_json()[1]['categories'], default)


if __name__ == '__main__':
    unittest.main()
