import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from core import auth
from core.store import Store
from core.wsgi_app import create_wsgi_app


class MaintenancePermissions(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, KAYAN_REQUIRE_AUTH='1', KAYAN_ADMIN_USER='owner', KAYAN_ADMIN_PASS='test-owner')
        env.start()
        self.addCleanup(env.stop)
        self.app = create_wsgi_app(temp.name)
        self.store = Store(Path(temp.name) / 'kayan.sqlite3')
        self.owner = auth.login(self.store, 'owner', 'test-owner')
        self.profile = dict(username='second', display_name='Second', password='test-user', role_id='admin')
        self.profile['id'] = auth.save_user(self.store, self.profile, actor=self.owner[1])['id']
        self.admin = auth.login(self.store, 'second', 'test-user')

    def request(self, session, path, data=None):
        token, user = session
        body = json.dumps(data).encode() if data is not None else b''
        env = {'PATH_INFO': '/api/' + path, 'REQUEST_METHOD': 'POST' if body else 'GET',
               'HTTP_COOKIE': 'kayan_session=' + token, 'HTTP_X_KAYAN_TOKEN': user['csrf_token'],
               'CONTENT_LENGTH': str(len(body)), 'wsgi.input': io.BytesIO(body)}
        statuses = []
        response = b''.join(self.app(env, lambda status, headers: statuses.append(int(status[:3]))))
        return statuses[0], json.loads(response)

    def test_full_admin_cannot_grant_or_change_maintenance(self):
        self.assertTrue(auth.has_permission(self.admin[1], 'users:manage'))
        self.assertFalse(auth.has_permission(self.admin[1], auth.MAINTENANCE))
        for path in ('auth/settings', 'auth/maintenance'):
            self.assertEqual(self.request(self.admin, path, {'maintenance_mode': True})[0], 403)
        for data in [dict(self.profile, can_manage_maintenance=True),
                     dict(self.profile, id=self.owner[1]['id'], username='owner')]:
            self.assertEqual(self.request(self.admin, 'auth/users', data)[0], 403)
        settings = self.request(self.admin, 'auth/settings')[1]['settings']
        self.assertNotIn('maintenance_mode', settings)
        self.assertNotIn('maintenance_message', settings)
        self.assertEqual(self.request(self.owner, 'auth/settings', {'maintenance_message':'Protected'})[0], 200)
        self.assertEqual(self.request(self.admin, 'auth/settings', {'system_notice':'Notice'})[0], 200)
        self.assertEqual(auth.get_system_settings(self.store)['maintenance_message'], 'Protected')
        self.assertEqual(self.request(self.admin, 'auth/users', dict(self.profile, extra_permissions=['maintenance:manage']))[0], 200)
        self.assertFalse(auth.can_maintain(auth.resolve_session(self.store, self.admin[0])))

    def test_maintenance_applies_to_existing_sessions_and_login(self):
        viewer = dict(self.profile, role_id='viewer', can_manage_maintenance=True)
        self.assertEqual(self.request(self.owner, 'auth/users', viewer)[0], 200)
        self.assertEqual(self.request(self.owner, 'auth/settings', {'maintenance_mode': True, 'read_only_mode': True})[0], 200)
        self.assertEqual(self.request(self.admin, 'works')[0], 200)
        new = auth.login(self.store, 'second', 'test-user')
        self.assertEqual(self.request(new, 'auth/maintenance', {'maintenance_mode': False})[0], 200)
        self.assertTrue(auth.get_system_settings(self.store)['read_only_mode'])
        self.assertEqual(self.request(self.owner, 'auth/users', dict(self.profile, can_manage_maintenance=False))[0], 200)
        self.assertEqual(self.request(self.owner, 'auth/settings', {'maintenance_mode': True})[0], 200)
        for path in ('auth/me', 'auth/settings', 'works', 'state', 'fleet'):
            self.assertEqual(self.request(self.admin, path)[0], 503)
        with self.assertRaises(ValueError):
            auth.login(self.store, 'second', 'test-user')
        self.assertEqual(self.request(self.owner, 'works')[0], 200)
        self.assertEqual(self.request(self.owner, 'auth/maintenance', {'maintenance_mode': False})[0], 200)
        self.assertEqual(self.request(self.admin, 'works')[0], 200)
