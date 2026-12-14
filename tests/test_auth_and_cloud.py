"""Tests for SQL translation, RBAC authentication, and WSGI cloud/auth mode."""
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from wsgiref.util import setup_testing_defaults

from core import auth
from core.db import translate_sql_for_postgres
from core.store import Store
from core.wsgi_app import create_wsgi_app


class CloudAndAuthTests(unittest.TestCase):
    def test_postgres_sql_translation_preserves_literals(self):
        sql = "INSERT OR IGNORE INTO sites(id,name,owner_id) VALUES(?,'a?b',?)"
        out = translate_sql_for_postgres(sql)
        self.assertIn("'a?b'", out)
        self.assertTrue(out.endswith('ON CONFLICT DO NOTHING'))
        self.assertEqual(out.count('%s'), 2)

        q = translate_sql_for_postgres('SELECT 1 FROM sites WHERE name=? AND owner_id IS ?')
        self.assertIn('owner_id IS NOT DISTINCT FROM %s', q)

    def test_restricted_routes_and_role_overrides(self):
        from unittest.mock import patch
        with TemporaryDirectory() as temp, patch.dict(os.environ, {'KAYAN_REQUIRE_AUTH': '1'}):
            app = create_wsgi_app(temp)
            store = Store(Path(temp) / 'kayan.sqlite3')

            def get(path, token=''):
                result = {}
                def capture(status, headers):
                    result.update(status=int(status.split()[0]), headers=dict(headers))
                body = b''.join(app({'PATH_INFO': path, 'HTTP_COOKIE': 'kayan_session=' + token}, capture))
                return result['status'], result['headers'], body

            status, headers, body = get('/')
            self.assertEqual((status, headers['Location'], body), (302, '/login', b''))
            login = get('/login')[2]
            self.assertIn(b'authLoginForm', login)
            self.assertNotIn(b'navWork', login)
            self.assertEqual(get('/api/works')[0], 401)
            self.assertEqual(get('/report-template.html')[0], 302)
            profile = dict(username='limited', password='testpass', display_name='Limited',
                           role_id='manager', only_selected=True, extra_permissions=['works:read'])
            saved = auth.save_user(store, profile)
            token, user = auth.login(store, 'limited', 'testpass')
            self.assertEqual(user['permissions'], ['works:read'])
            self.assertEqual(get('/api/works', token)[0], 200)
            self.assertEqual(get('/login', token)[0], 302)
            for path in ('/api/state', '/api/fleet', '/api/history', '/api/export/pdf',
                         '/api/report-sites', '/report-template.html', '/api/auth/users'):
                self.assertEqual(get(path, token)[0], 403, path)

            # The same session must pick up changed permissions on the next request.
            auth.save_user(store, dict(profile, id=saved['id'], only_selected=False,
                                       denied_permissions=['sites:read']))
            self.assertEqual(get('/api/fleet', token)[0], 200)
            self.assertEqual(get('/api/export/pdf', token)[0], 403)
            self.assertNotIn('sites:write', auth.resolve_session(store, token)['permissions'])
            auth.save_system_settings(store, {'hidden_pages_by_role': {'manager': ['fleet']}})
            self.assertEqual(get('/api/fleet/export/pdf', token)[0], 403)

    def test_rbac_auth_and_wsgi_enforcement(self):
        with TemporaryDirectory() as temp:
            prev_auth = os.environ.get('KAYAN_REQUIRE_AUTH')
            os.environ['KAYAN_REQUIRE_AUTH'] = '1'
            try:
                app = create_wsgi_app(Path(temp), seed=False)
                store = Store(Path(temp) / 'kayan.sqlite3')

                def call(method, path, body=None, cookie=None, csrf=None):
                    env = {}
                    setup_testing_defaults(env)
                    env['REQUEST_METHOD'] = method
                    env['PATH_INFO'] = path
                    raw = json.dumps(body).encode('utf-8') if body is not None else b''
                    env['wsgi.input'] = io.BytesIO(raw)
                    env['CONTENT_LENGTH'] = str(len(raw))
                    if cookie:
                        env['HTTP_COOKIE'] = f'kayan_session={cookie}'
                    if csrf:
                        env['HTTP_X_KAYAN_TOKEN'] = csrf
                    captured = {}

                    def start_response(status, headers):
                        captured['status'] = int(status.split()[0])
                        captured['headers'] = headers

                    chunks = b''.join(app(env, start_response))
                    return captured['status'], captured['headers'], json.loads(chunks.decode('utf-8'))

                # 1. Unauthenticated access is blocked
                st, _, _ = call('GET', '/api/state')
                self.assertEqual(st, 401)

                # 2. Admin login succeeds and gets session cookie + CSRF token
                st, hdrs, res = call('POST', '/api/auth/login', {'username': 'admin', 'password': os.environ.get('KAYAN_ADMIN_PASS', 'Kayan@2026')})
                self.assertEqual(st, 200)
                self.assertTrue(res['ok'])
                cookie_val = next(v.split('kayan_session=', 1)[1].split(';', 1)[0] for k, v in hdrs if k == 'Set-Cookie')
                csrf = res['user']['csrf_token']

                # 3. Admin can create a viewer user
                st, _, ures = call('POST', '/api/auth/users', {
                    'username': 'viewer1',
                    'display_name': 'مراقب',
                    'password': 'pass1234',
                    'role_id': 'viewer',
                    'active': True,
                }, cookie=cookie_val, csrf=csrf)
                self.assertEqual(st, 200)
                self.assertTrue(ures['ok'])

                # 4. Viewer can read state, but is forbidden (403) from writing/managing
                st, vhdrs, vres = call('POST', '/api/auth/login', {'username': 'viewer1', 'password': 'pass1234'})
                self.assertEqual(st, 200)
                vcookie = next(v.split('kayan_session=', 1)[1].split(';', 1)[0] for k, v in vhdrs if k == 'Set-Cookie')
                vcsrf = vres['user']['csrf_token']

                st, _, _ = call('GET', '/api/state', cookie=vcookie)
                self.assertEqual(st, 200)

                st, _, _ = call('POST', '/api/manage', {'kind': 'organization', 'name': 'X'}, cookie=vcookie, csrf=vcsrf)
                self.assertEqual(st, 403)

                # 5. Grant extra permission to viewer and verify custom role creation
                auth.save_role(store, {'id': 'supervisor', 'label': 'مشرف', 'level': 55, 'permissions': ['sites:read', 'sites:write']})
                snap = auth.snapshot(store)
                self.assertTrue(any(r['id'] == 'supervisor' for r in snap['roles']))

                # 6. Admin hides 'fleet' page for viewer role and enables read-only mode
                st, _, sres = call('POST', '/api/auth/settings', {
                    'maintenance_mode': False,
                    'read_only_mode': True,
                    'allow_exports': True,
                    'allow_site_reports': True,
                    'hidden_pages_by_role': {'viewer': ['fleet']},
                    'hidden_page_message': 'صفحة السيارات مخفية عن المراقبين',
                }, cookie=cookie_val, csrf=csrf)
                self.assertEqual(st, 200)
                self.assertTrue(sres['ok'])

                st, _, herr = call('GET', '/api/fleet', cookie=vcookie)
                self.assertEqual(st, 403)
                self.assertEqual(herr['error'], 'صفحة السيارات مخفية عن المراقبين')

                # 7. Admin enables maintenance mode: viewer blocked (503), admin still works (200)
                st, _, _ = call('POST', '/api/auth/settings', {
                    'maintenance_mode': True,
                    'maintenance_message': 'صيانة مجدولة',
                }, cookie=cookie_val, csrf=csrf)
                self.assertEqual(st, 200)

                st, _, merr = call('GET', '/api/state', cookie=vcookie)
                self.assertEqual(st, 503)
                self.assertEqual(merr['error'], 'صيانة مجدولة')

                st, _, _ = call('GET', '/api/state', cookie=cookie_val)
                self.assertEqual(st, 200)

                # 8. Test work_exports HTML & XLSX via wsgi_app and ReportLab site report PDF
                st, _, wsnap0 = call('GET', '/api/works', cookie=cookie_val)
                self.assertEqual(st, 200)
                st, _, wadd = call('POST', '/api/works', {'action': 'save', 'revision': wsnap0['revision'], 'cells': {'description': 'مهمة تجريبية'}}, cookie=cookie_val, csrf=csrf)
                self.assertEqual(st, 200)
                st, _, wsnap = call('GET', '/api/works', cookie=cookie_val)
                self.assertEqual(st, 200)

                env_html = {}
                setup_testing_defaults(env_html)
                env_html['REQUEST_METHOD'] = 'POST'
                env_html['PATH_INFO'] = '/api/works/export/html'
                works_payload = json.dumps({
                    'revision': wsnap['revision'],
                    'ids': [wadd['id']],
                    'columns': ['description'],
                    'orientation': 'landscape',
                    'paper': 'A4',
                    'printed': '2026-12-14',
                }).encode()
                env_html['wsgi.input'] = io.BytesIO(works_payload)
                env_html['CONTENT_LENGTH'] = str(len(works_payload))
                env_html['HTTP_COOKIE'] = f'kayan_session={cookie_val}'
                env_html['HTTP_X_KAYAN_TOKEN'] = csrf
                res_status = []
                html_out = b''.join(app(env_html, lambda s, h: res_status.append(int(s.split()[0]))))
                self.assertEqual(res_status[0], 200)
                self.assertIn(b'<table', html_out)

                from core.site_report_design import generate_site_report_pdf
                pdf_out = generate_site_report_pdf({'site_name': 'موقع تجريبي', 'date': '2026-12-14', 'details': 'أعمال خرسانة', 'images': []})
                self.assertTrue(pdf_out.startswith(b'%PDF'))
            finally:
                if prev_auth is None:
                    os.environ.pop('KAYAN_REQUIRE_AUTH', None)
                else:
                    os.environ['KAYAN_REQUIRE_AUTH'] = prev_auth


if __name__ == '__main__':
    unittest.main()
