from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from api import index
from core import auth, store
from core.wsgi_app import create_wsgi_app


class CloudPerformanceTests(TestCase):
    def test_cold_static_requests_do_not_initialize_database(self):
        with patch.object(index, '_CACHED_APP', None), patch.object(index, 'create_wsgi_app') as init:
            for path in ('/app.js', '/style.css', '/assets/company-logo.png'):
                statuses = []
                body = index.app({'PATH_INFO': path, 'HTTP_COOKIE': 'kayan_session=test'},
                                 lambda status, headers: statuses.append(status))
                self.assertEqual(statuses, ['200 OK'])
                self.assertTrue(body[0])
            init.assert_not_called()

    def test_authenticated_reads_use_two_checkouts_and_keep_new_week_entries(self):
        with TemporaryDirectory() as temp:
            app = create_wsgi_app(temp)
            db = store.Store(Path(temp) / 'kayan.sqlite3')
            with db.connect() as conn:
                conn.execute("INSERT INTO sites(id,name) VALUES('s','site')")
                conn.execute("INSERT INTO assignments(id,site_id,label,active_from) VALUES('a','s','work','2026-08-09')")
            day = '2026-08-13'
            first = db.snapshot(day)
            self.assertEqual(first['rows'][0]['values'], [0,0,None,None,None,None,None])
            self.assertEqual(first, db.snapshot(day))
            import os
            token, _ = auth.login(db, 'admin', os.environ.get('KAYAN_ADMIN_PASS', 'Kayan@2026'))
            for path in ('/api/state', '/api/works', '/api/fleet', '/api/auth/me'):
                with self.subTest(path=path), patch.object(store, 'open_connection', wraps=store.open_connection) as connect:
                    statuses = []
                    env = {'PATH_INFO': path, 'QUERY_STRING': 'day=' + day,
                           'HTTP_COOKIE': 'kayan_session=' + token}
                    body = app(env, lambda status, headers: statuses.append(status))
                    self.assertEqual(statuses, ['200 OK'], body)
                    self.assertEqual(connect.call_count, 1 if path == '/api/auth/me' else 2)

    def test_vercel_work_export_returns_pdf_in_one_request(self):
        import io
        import json
        import os
        from core import work_register
        with TemporaryDirectory() as temp:
            app = create_wsgi_app(temp)
            db = store.Store(Path(temp) / 'kayan.sqlite3')
            token, user = auth.login(db, 'admin', os.environ.get('KAYAN_ADMIN_PASS', 'Kayan@2026'))
            ident = work_register.mutate(db, dict(action='save', revision=0,
                                                  cells={'description': 'متابعة الأعمال'}))
            request = json.dumps(dict(ids=[ident], revision=1, columns=['description'])).encode()
            for fmt in ('html', 'pdf', 'xlsx'):
                with self.subTest(fmt=fmt), patch.dict(os.environ, {'VERCEL': '1'}):
                    result = {}
                    env = {'PATH_INFO': '/api/works/export/' + fmt, 'REQUEST_METHOD': 'POST',
                           'HTTP_COOKIE': 'kayan_session=' + token, 'HTTP_X_KAYAN_TOKEN': user['csrf_token'],
                           'CONTENT_LENGTH': str(len(request)), 'wsgi.input': io.BytesIO(request)}
                    body = b''.join(app(env, lambda status, headers: result.update(status=status, **dict(headers))))
                    self.assertEqual(result['status'], '200 OK', body[:200])
                    if fmt == 'html':
                        self.assertIn(b'/assets/fonts/Dubai-Regular.ttf', body)
                        self.assertNotIn(b'base64,', body)
                    elif fmt == 'pdf':
                        self.assertEqual(result['Content-Type'], 'application/pdf')
                        self.assertTrue(body.startswith(b'%PDF-') and body.rstrip().endswith(b'%%EOF'))
                    else:
                        self.assertTrue(body.startswith(b'PK'))
