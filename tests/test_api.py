"""API and model tests for the Chore Calendar app."""
import os
import tempfile
import unittest

from fastapi.testclient import TestClient

import database
import main
from database import init_db, seed_if_empty
from models import _parse_people_json
from recurrence import chore_applies_on_date, dates_for_chore_in_month, occurrence_index_for_date


def client_with_fresh_db(admin_user='family', admin_pass='changeme'):
    """Return (TestClient, db_path) using a temporary database."""
    os.environ.setdefault('CHORE_SECRET_KEY', 'test-secret-key')
    os.environ['CHORE_AUTH_USER'] = admin_user
    os.environ['CHORE_AUTH_PASSWORD'] = admin_pass
    os.environ.setdefault('CHORE_DEFAULT_USER_PASSWORD', 'changeme')
    os.environ['CHORE_PBKDF2_ITERATIONS'] = '1000'
    fd, path = tempfile.mkstemp(suffix='.db')
    os.close(fd)
    database.DB_PATH = path
    init_db()
    seed_if_empty()
    client = TestClient(main.app, base_url="https://testserver")
    login = client.post('/api/auth/login', json={'username': admin_user, 'password': admin_pass})
    if login.status_code != 200:
        raise RuntimeError(f'Test login failed: {login.status_code} {login.text}')
    return client, path


def login_as(client, username, password):
    client.post('/api/auth/logout')
    return client.post('/api/auth/login', json={'username': username, 'password': password})


class TestRecurrence(unittest.TestCase):
    def test_weekly_recurrence(self):
        chore = {'start_date': '2026-05-01', 'end_date': '2026-05-31', 'recurrence': 'weekly'}
        days = sum(1 for d in range(1, 32) if chore_applies_on_date(chore, f'2026-05-{d:02d}'))
        self.assertEqual(days, 5)

    def test_monthly_recurrence(self):
        chore = {'start_date': '2026-05-15', 'end_date': '2026-12-15', 'recurrence': 'monthly'}
        may_days = sum(1 for d in range(1, 32) if chore_applies_on_date(chore, f'2026-05-{d:02d}'))
        self.assertEqual(may_days, 1)

    def test_dates_for_chore_in_month(self):
        chore = {'start_date': '2026-05-01', 'end_date': '2026-05-31', 'recurrence': 'weekly'}
        dates = dates_for_chore_in_month(chore, '2026-05')
        self.assertEqual(len(dates), 5)

    def test_skip_date_removes_occurrence(self):
        chore = {'start_date': '2026-05-01', 'end_date': '2026-05-31', 'recurrence': 'weekly'}
        self.assertFalse(chore_applies_on_date(chore, '2026-05-08', skip_dates=['2026-05-08']))
        self.assertTrue(chore_applies_on_date(chore, '2026-05-15', skip_dates=['2026-05-08']))

    def test_occurrence_index_for_date(self):
        chore = {'start_date': '2026-05-01', 'end_date': '2026-05-31', 'recurrence': 'weekly'}
        self.assertEqual(occurrence_index_for_date(chore, '2026-05-01'), 0)
        self.assertEqual(occurrence_index_for_date(chore, '2026-05-08'), 1)
        self.assertEqual(occurrence_index_for_date(chore, '2026-05-15'), 2)

    def test_occurrence_index_daily(self):
        chore = {'start_date': '2026-05-01', 'end_date': '2026-05-31', 'recurrence': 'daily'}
        self.assertEqual(occurrence_index_for_date(chore, '2026-05-01'), 0)
        self.assertEqual(occurrence_index_for_date(chore, '2026-05-05'), 4)

    def test_parse_people_json_filters_nulls(self):
        raw = '{"id":null,"name":null,"color":null,"emoji":null}'
        self.assertEqual(_parse_people_json(raw), [])


class TestAPI(unittest.TestCase):
    def test_rejects_empty_person_ids(self):
        client, path = client_with_fresh_db()
        try:
            with client:
                r = client.post('/api/chores', json={
                    'title': 'Bad',
                    'start_date': '2026-05-01',
                    'end_date': '2026-05-01',
                    'person_ids': [],
                })
                self.assertEqual(r.status_code, 400)
                self.assertIn('At least one', r.json()['detail'])
        finally:
            os.remove(path)

    def test_rejects_unknown_person_ids(self):
        client, path = client_with_fresh_db()
        try:
            with client:
                r = client.post('/api/chores', json={
                    'title': 'Bad',
                    'start_date': '2026-05-01',
                    'end_date': '2026-05-01',
                    'person_ids': [9999],
                })
                self.assertEqual(r.status_code, 400)
                self.assertIn('Unknown', r.json()['detail'])
        finally:
            os.remove(path)

    def test_create_chore_records_admin_creator(self):
        client, path = client_with_fresh_db()
        try:
            with client:
                r = client.post('/api/chores', json={
                    'title': 'Test chore',
                    'start_date': '2026-05-01',
                    'end_date': '2026-05-31',
                    'recurrence': 'weekly',
                    'person_ids': [1],
                })
                self.assertEqual(r.status_code, 201)
                data = r.json()
                self.assertEqual(data['people'][0]['id'], 1)
                self.assertIn('occurrence_dates', data)
                self.assertIn('completed_dates', data)
                self.assertEqual(data['created_by'], 'Family Admin')
                self.assertIsNone(data['updated_by'])
        finally:
            os.remove(path)

    def test_person_login_and_chore_audit(self):
        client, path = client_with_fresh_db()
        try:
            with client:
                login = login_as(client, 'mom', 'changeme')
                self.assertEqual(login.status_code, 200)
                me = client.get('/api/auth/me').json()
                self.assertEqual(me['display_name'], 'Mom')
                self.assertFalse(me['is_admin'])
                r = client.post('/api/chores', json={
                    'title': 'Mom chore',
                    'start_date': '2026-05-01',
                    'end_date': '2026-05-01',
                    'person_ids': [1],
                })
                self.assertEqual(r.status_code, 201)
                self.assertEqual(r.json()['created_by'], 'Mom')
        finally:
            os.remove(path)

    def test_update_chore_records_modifier(self):
        client, path = client_with_fresh_db()
        try:
            with client:
                login_as(client, 'dad', 'changeme')
                create = client.post('/api/chores', json={
                    'title': 'Original',
                    'start_date': '2026-05-01',
                    'end_date': '2026-05-01',
                    'person_ids': [1],
                })
                chore_id = create.json()['id']
                update = client.put(f'/api/chores/{chore_id}', json={
                    'title': 'Updated',
                    'start_date': '2026-05-01',
                    'end_date': '2026-05-01',
                    'person_ids': [1],
                })
                self.assertEqual(update.status_code, 200)
                data = update.json()
                self.assertEqual(data['title'], 'Updated')
                self.assertEqual(data['created_by'], 'Dad')
                self.assertEqual(data['updated_by'], 'Dad')
                self.assertIsNotNone(data['updated_at'])
        finally:
            os.remove(path)

    def test_non_admin_cannot_manage_people(self):
        client, path = client_with_fresh_db()
        try:
            with client:
                login_as(client, 'kid1', 'changeme')
                r = client.post('/api/people', json={
                    'name': 'Guest',
                    'color': '#123456',
                    'emoji': '🙂',
                    'username': 'guest',
                    'password': 'secret',
                })
                self.assertEqual(r.status_code, 403)
        finally:
            os.remove(path)

    def test_admin_can_create_person_and_reset_password(self):
        client, path = client_with_fresh_db()
        try:
            with client:
                create = client.post('/api/people', json={
                    'name': 'Guest',
                    'color': '#123456',
                    'emoji': '🙂',
                    'username': 'guest',
                    'password': 'secret',
                })
                self.assertEqual(create.status_code, 201)
                self.assertEqual(create.json()['username'], 'guest')
                person_id = create.json()['id']
                login_as(client, 'guest', 'secret')
                self.assertEqual(client.get('/api/auth/me').json()['display_name'], 'Guest')
                login_as(client, 'family', 'changeme')
                reset = client.post(
                    f'/api/people/{person_id}/reset-password',
                    json={'password': 'newpass'},
                )
                self.assertEqual(reset.status_code, 200)
                login_as(client, 'guest', 'newpass')
                self.assertEqual(client.get('/api/auth/me').status_code, 200)
                bad = login_as(client, 'guest', 'secret')
                self.assertEqual(bad.status_code, 401)
        finally:
            os.remove(path)

    def test_per_date_completion(self):
        client, path = client_with_fresh_db()
        try:
            with client:
                create = client.post('/api/chores', json={
                    'title': 'Daily chore',
                    'start_date': '2026-05-01',
                    'end_date': '2026-05-31',
                    'recurrence': 'daily',
                    'person_ids': [1],
                })
                chore_id = create.json()['id']
                complete = client.patch(
                    f'/api/chores/{chore_id}/complete?month=2026-05',
                    json={'date': '2026-05-05', 'completed': True},
                )
                self.assertEqual(complete.status_code, 200)
                self.assertIn('2026-05-05', complete.json()['completed_dates'])
                listing = client.get('/api/chores?month=2026-05').json()
                chore = next(c for c in listing if c['id'] == chore_id)
                self.assertIn('2026-05-05', chore['completed_dates'])
                self.assertNotIn('2026-05-06', chore['completed_dates'])
        finally:
            os.remove(path)

    def test_complete_rejects_invalid_date(self):
        client, path = client_with_fresh_db()
        try:
            with client:
                create = client.post('/api/chores', json={
                    'title': 'Weekly chore',
                    'start_date': '2026-05-01',
                    'end_date': '2026-05-31',
                    'recurrence': 'weekly',
                    'person_ids': [1],
                })
                chore_id = create.json()['id']
                r = client.patch(
                    f'/api/chores/{chore_id}/complete',
                    json={'date': '2026-05-02', 'completed': True},
                )
                self.assertEqual(r.status_code, 400)
        finally:
            os.remove(path)

    def test_delete_person_blocked_when_sole_assignee(self):
        client, path = client_with_fresh_db()
        try:
            with client:
                client.post('/api/chores', json={
                    'title': 'Solo chore',
                    'start_date': '2026-05-01',
                    'end_date': '2026-05-01',
                    'person_ids': [1],
                })
                r = client.delete('/api/people/1')
                self.assertEqual(r.status_code, 409)
                self.assertIn('sole assignee', r.json()['detail'])
        finally:
            os.remove(path)

    def test_chore_points_default_and_custom(self):
        client, path = client_with_fresh_db()
        try:
            with client:
                r = client.post('/api/chores', json={
                    'title': 'Default points',
                    'start_date': '2026-05-01',
                    'end_date': '2026-05-01',
                    'person_ids': [1],
                })
                self.assertEqual(r.status_code, 201)
                self.assertEqual(r.json()['points'], 1)

                r2 = client.post('/api/chores', json={
                    'title': 'High value',
                    'start_date': '2026-05-01',
                    'end_date': '2026-05-01',
                    'person_ids': [1],
                    'points': 5,
                })
                self.assertEqual(r2.status_code, 201)
                self.assertEqual(r2.json()['points'], 5)
        finally:
            os.remove(path)

    def test_stats_endpoint(self):
        client, path = client_with_fresh_db()
        try:
            with client:
                create = client.post('/api/chores', json={
                    'title': 'Daily task',
                    'start_date': '2026-05-01',
                    'end_date': '2026-05-31',
                    'recurrence': 'daily',
                    'person_ids': [1],
                    'points': 2,
                })
                chore_id = create.json()['id']
                client.patch(f'/api/chores/{chore_id}/complete',
                             json={'date': '2026-05-01', 'completed': True})
                client.patch(f'/api/chores/{chore_id}/complete',
                             json={'date': '2026-05-02', 'completed': True})
                r = client.get('/api/stats?range=30')
                self.assertEqual(r.status_code, 200)
                data = r.json()
                self.assertIn('people', data)
                person1 = next(p for p in data['people'] if p['id'] == 1)
                self.assertEqual(person1['total_completions'], 2)
                self.assertEqual(person1['total_points'], 4)
                self.assertGreaterEqual(person1['current_streak'], 0)
        finally:
            os.remove(path)

    def test_rotation_order_stored_and_returned(self):
        client, path = client_with_fresh_db()
        try:
            with client:
                r = client.post('/api/chores', json={
                    'title': 'Rotation chore',
                    'start_date': '2026-05-01',
                    'end_date': '2026-05-31',
                    'recurrence': 'weekly',
                    'person_ids': [1, 2],
                    'rotation_order': [1, 2],
                })
                self.assertEqual(r.status_code, 201)
                data = r.json()
                self.assertEqual(data['rotation_order'], [1, 2])
                upd = client.put(f'/api/chores/{data["id"]}', json={
                    'title': 'Rotation chore',
                    'start_date': '2026-05-01',
                    'end_date': '2026-05-31',
                    'recurrence': 'weekly',
                    'person_ids': [1, 2],
                    'rotation_order': [2, 1],
                })
                self.assertEqual(upd.status_code, 200)
                self.assertEqual(upd.json()['rotation_order'], [2, 1])
        finally:
            os.remove(path)

    def test_skip_and_unskip_chore_date(self):
        client, path = client_with_fresh_db()
        try:
            with client:
                create = client.post('/api/chores', json={
                    'title': 'Weekly task',
                    'start_date': '2026-05-01',
                    'end_date': '2026-05-31',
                    'recurrence': 'weekly',
                    'person_ids': [1],
                })
                chore_id = create.json()['id']
                r = client.patch(f'/api/chores/{chore_id}/skip?month=2026-05',
                                 json={'date': '2026-05-08', 'skipped': True})
                self.assertEqual(r.status_code, 200)
                data = r.json()
                self.assertIn('2026-05-08', data['skipped_dates'])
                self.assertNotIn('2026-05-08', data['occurrence_dates'])
                r2 = client.patch(f'/api/chores/{chore_id}/skip?month=2026-05',
                                  json={'date': '2026-05-08', 'skipped': False})
                self.assertEqual(r2.status_code, 200)
                self.assertNotIn('2026-05-08', r2.json()['skipped_dates'])
                self.assertIn('2026-05-08', r2.json()['occurrence_dates'])
        finally:
            os.remove(path)

    def test_seed_creates_people_not_chores(self):
        client, path = client_with_fresh_db()
        try:
            with client:
                month = __import__('datetime').datetime.now().strftime('%Y-%m')
                chores = client.get(f'/api/chores?month={month}').json()
                self.assertEqual(chores, [])
                people = client.get('/api/people').json()
                self.assertEqual(len(people), 4)
                self.assertTrue(all(p.get('username') for p in people))
        finally:
            os.remove(path)


class TestAuth(unittest.TestCase):
    def test_stale_session_without_admin_flag(self):
        _, path = client_with_fresh_db()
        try:
            from auth import SESSION_ACCOUNT_ID_KEY, SESSION_IS_ADMIN_KEY, SESSION_KEY, SESSION_USERNAME_KEY, sync_session_account
            session = {SESSION_KEY: True, SESSION_USERNAME_KEY: 'family'}
            account = sync_session_account(session)
            self.assertIsNotNone(account)
            self.assertTrue(account['is_admin'])
            self.assertTrue(session[SESSION_IS_ADMIN_KEY])
            self.assertIn(SESSION_ACCOUNT_ID_KEY, session)
        finally:
            os.remove(path)

    def test_login_and_logout(self):
        os.environ['CHORE_SECRET_KEY'] = 'test-secret-key'
        os.environ['CHORE_AUTH_USER'] = 'family'
        os.environ['CHORE_AUTH_PASSWORD'] = 'secret'
        os.environ['CHORE_PBKDF2_ITERATIONS'] = '1000'
        fd, path = tempfile.mkstemp(suffix='.db')
        os.close(fd)
        database.DB_PATH = path
        init_db()
        seed_if_empty()
        try:
            with TestClient(main.app, base_url="https://testserver") as client:
                bad = client.post('/api/auth/login', json={'username': 'family', 'password': 'wrong'})
                self.assertEqual(bad.status_code, 401)
                unauth = client.get('/api/people')
                self.assertEqual(unauth.status_code, 401)
                good = client.post('/api/auth/login', json={'username': 'family', 'password': 'secret'})
                self.assertEqual(good.status_code, 200)
                me = client.get('/api/auth/me').json()
                self.assertTrue(me['is_admin'])
                self.assertEqual(me['display_name'], 'Family Admin')
                people = client.get('/api/people')
                self.assertEqual(people.status_code, 200)
                client.post('/api/auth/logout')
                again = client.get('/api/people')
                self.assertEqual(again.status_code, 401)
        finally:
            os.remove(path)


class TestPasswords(unittest.TestCase):
    def test_hash_and_verify(self):
        from passwords import hash_password, verify_password
        stored = hash_password('hunter2')
        self.assertTrue(verify_password('hunter2', stored))
        self.assertFalse(verify_password('wrong', stored))


class TestConfig(unittest.TestCase):
    def setUp(self):
        self.client, self.db_path = client_with_fresh_db()

    def tearDown(self):
        os.unlink(self.db_path)

    def test_config_returns_app_name_and_version(self):
        resp = self.client.get('/api/config')
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn('app_name', data)
        self.assertIn('version', data)
        self.assertIsInstance(data['app_name'], str)
        self.assertGreater(len(data['app_name']), 0)

    def test_config_is_public(self):
        """Config endpoint must be accessible without authentication."""
        unauthenticated = TestClient(main.app, base_url="https://testserver")
        resp = unauthenticated.get('/api/config')
        self.assertEqual(resp.status_code, 200)


if __name__ == '__main__':
    unittest.main()
