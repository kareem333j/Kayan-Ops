"""WSGI application for Vercel (PostgreSQL + Auth/RBAC) and portable deployments."""
from datetime import date
from http import cookies
from pathlib import Path
from urllib.parse import parse_qs, quote
import json
import mimetypes
import os
import re
import secrets
import tempfile
import uuid
import zipfile

from core import auth, exports, fleet, fleet_exports, work_exports, work_register
from core.db import DB_ERRORS, is_postgres_dsn
from core.import_preview import preview
from core.store import Store, fingerprint

ROOT = Path(__file__).resolve().parent.parent

STATUS_TEXT = {
    200: '200 OK',
    400: '400 Bad Request',
    401: '401 Unauthorized',
    403: '403 Forbidden',
    404: '404 Not Found',
    500: '500 Internal Server Error',
    503: '503 Service Unavailable',
}

STATIC_WEB = {
    '/', '/app.js', '/auth.js', '/fleet.js', '/works.js', '/works.css',
    '/site-reports.js', '/style.css', '/favicon.svg', '/report-template.html',
}


def _env_truthy(name):
    return os.environ.get(name, '').strip().lower() in ('1', 'true', 'yes', 'on')


def _render_site_report_html(data):
    from core.site_report_design import render_report_html
    return render_report_html(
        site_name=data.get('site_name', ''),
        report_date=data.get('date', date.today().isoformat()),
        details=data.get('details', ''),
        images=data.get('images', []),
        root_dir=ROOT,
    )


def _find_postgres_dsn():
    for key in ('DATABASE_URL', 'POSTGRES_URL', 'STORAGE_DATABASE_URL', 'STORAGE_POSTGRES_URL', 'POSTGRES_PRISMA_URL'):
        val = os.environ.get(key, '').strip()
        if is_postgres_dsn(val):
            return val
    for key, val in os.environ.items():
        if (key.endswith('_DATABASE_URL') or key.endswith('_POSTGRES_URL')) and is_postgres_dsn(val.strip()):
            return val.strip()
    return None


def create_wsgi_app(dsn_or_dir=None, seed=False):
    dsn = dsn_or_dir or _find_postgres_dsn()
    if dsn and is_postgres_dsn(str(dsn)):
        store = Store(str(dsn))
        data_dir = Path(tempfile.gettempdir()) / 'kayan-cloud'
    elif _env_truthy('VERCEL'):
        raise RuntimeError('لم يتم العثور على رابط قاعدة بيانات PostgreSQL (DATABASE_URL / POSTGRES_URL). تأكد من ربط Neon Postgres بالمشروع ثم أعد النشر.')
    else:
        data_dir = Path(dsn or ROOT / 'data')
        store = Store(data_dir / 'kayan.sqlite3')

    uploads = data_dir / 'uploads'
    backups = data_dir / 'backups'
    uploads.mkdir(parents=True, exist_ok=True)
    backups.mkdir(parents=True, exist_ok=True)

    if seed and not store.is_postgres:
        with store.connect() as db:
            empty = not db.execute('SELECT 1 FROM weeks').fetchone()
        if empty:
            sources = list(ROOT.glob('*.xlsx'))
            if len(sources) == 1:
                initial = preview(sources[0])
                store.commit_import(store.import_plan(initial, fingerprint(sources[0])))

    local_csrf_token = secrets.token_urlsafe(32)

    def require_auth_mode():
        return store.is_postgres or _env_truthy('VERCEL') or _env_truthy('KAYAN_REQUIRE_AUTH')

    def build_response(start_response, data, content_type='application/json; charset=utf-8',
                       status=200, filename=None, extra_headers=None, cache_control='no-store'):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode('utf-8')
        headers = [
            ('Content-Type', content_type),
            ('Content-Length', str(len(data))),
            ('Cache-Control', cache_control),
            ('X-Content-Type-Options', 'nosniff'),
            ('Content-Security-Policy',
             "default-src 'self'; script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
             "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
             "font-src 'self' data: https://fonts.gstatic.com; img-src 'self' data:; "
             "object-src 'none'; frame-ancestors 'self'"),
        ]
        if filename:
            fallback = filename if filename.isascii() else 'kayan-report.' + filename.rsplit('.', 1)[-1]
            headers.append(('Content-Disposition',
                            f'attachment; filename="{fallback}"; filename*=UTF-8\'\'{quote(filename)}'))
        if extra_headers:
            headers.extend(extra_headers)
        start_response(STATUS_TEXT.get(status, f'{status} OK'), headers)
        return [data]

    def read_body(environ):
        try:
            length = int(environ.get('CONTENT_LENGTH') or 0)
        except ValueError:
            length = 0
        if length > 30 * 1024 * 1024:
            raise ValueError('حجم الملف يتجاوز الحد المسموح (30 ميجابايت)')
        return environ['wsgi.input'].read(length) if length > 0 else b''

    def get_cookie_token(environ):
        raw = environ.get('HTTP_COOKIE', '')
        if not raw:
            return None
        jar = cookies.SimpleCookie()
        try:
            jar.load(raw)
        except cookies.CookieError:
            return None
        m = jar.get('kayan_session')
        return m.value if m else None

    def make_session_cookie(value, max_age=14 * 86400, secure=False):
        parts = [f'kayan_session={value}', 'Path=/', 'HttpOnly', 'SameSite=Lax', f'Max-Age={max_age}']
        if secure:
            parts.append('Secure')
        return ('Set-Cookie', '; '.join(parts))

    def current_user(environ):
        tok = get_cookie_token(environ)
        return auth.resolve_session(store, tok)

    def check_access(environ, user, perm=None, write=False, page=None):
        auth_required = require_auth_mode()
        settings = auth.get_system_settings(store)
        is_admin = bool(user and user.get('role_id') == 'admin')

        if auth_required:
            if not user:
                if settings.get('maintenance_mode'):
                    return 503, settings.get('maintenance_message')
                return 401, 'يجب تسجيل الدخول أولًا'
            if settings.get('maintenance_mode') and not is_admin:
                return 503, settings.get('maintenance_message')
            if page and page in auth.get_hidden_pages(settings, user):
                return 403, settings.get('hidden_page_message')
            if settings.get('read_only_mode') and write and not is_admin:
                return 403, 'النظام في وضع القراءة فقط حاليًا من قِبل الإدارة'
            if not settings.get('allow_exports', True) and perm and perm.endswith(':export') and not is_admin:
                return 403, 'تم إيقاف التصدير مؤقتًا من قِبل الإدارة'
            if perm and not auth.has_permission(user, perm):
                return 403, 'ليست لديك صلاحية لتنفيذ هذا الإجراء'
            if write:
                sent = environ.get('HTTP_X_KAYAN_TOKEN', '')
                if not secrets.compare_digest(sent, user['csrf_token']):
                    return 403, 'أعد تحميل الصفحة قبل الحفظ'
            return None
        # Local non-auth mode preserves existing Host/Origin/X-Kayan-Token behavior.
        if user and settings.get('maintenance_mode') and not is_admin:
            return 503, settings.get('maintenance_message')
        if user and page and page in auth.get_hidden_pages(settings, user):
            return 403, settings.get('hidden_page_message')
        if user and settings.get('read_only_mode') and write and not is_admin:
            return 403, 'النظام في وضع القراءة فقط حاليًا من قِبل الإدارة'
        if user and perm and not auth.has_permission(user, perm):
            return 403, 'ليست لديك صلاحية لتنفيذ هذا الإجراء'
        if write:
            sent = environ.get('HTTP_X_KAYAN_TOKEN', '')
            expected_tok = user['csrf_token'] if user else local_csrf_token
            if not secrets.compare_digest(sent, expected_tok):
                return 403, 'أعد تحميل الصفحة قبل الحفظ'
        return None

    def wsgi_app(environ, start_response):
        method = environ.get('REQUEST_METHOD', 'GET').upper()
        path = environ.get('PATH_INFO', '/') or '/'
        query = {k: v[0] for k, v in parse_qs(environ.get('QUERY_STRING', '')).items()}
        is_https = environ.get('wsgi.url_scheme') == 'https' or environ.get('HTTP_X_FORWARDED_PROTO') == 'https'
        user = current_user(environ)
        csrf_token = user['csrf_token'] if user else local_csrf_token

        try:
            # --- Static files ---
            if method == 'GET' and path in STATIC_WEB:
                name = 'index.html' if path == '/' else path[1:]
                file_path = ROOT / 'web' / name
                if not file_path.is_file():
                    return build_response(start_response, {'error': 'غير موجود'}, status=404)
                cc = 'no-store' if path == '/' else 'public, max-age=86400'
                return build_response(start_response, file_path.read_bytes(),
                                      mimetypes.guess_type(name)[0] or 'text/plain', cache_control=cc)

            if method == 'GET' and path.startswith('/assets/'):
                rel = path[len('/assets/'):].lstrip('/')
                target = (ROOT / 'assets' / rel).resolve()
                assets_root = (ROOT / 'assets').resolve()
                if not str(target).startswith(str(assets_root)) or not target.is_file():
                    return build_response(start_response, {'error': 'غير موجود'}, status=404)
                return build_response(start_response, target.read_bytes(),
                                      mimetypes.guess_type(target.name)[0] or 'application/octet-stream',
                                      cache_control='public, max-age=604800')

            # --- Auth endpoints ---
            if method == 'GET' and path == '/api/auth/me':
                settings = auth.get_system_settings(store)
                return build_response(start_response, {
                    'authenticated': bool(user),
                    'require_auth': require_auth_mode(),
                    'user': user,
                    'system_settings': {
                        'maintenance_mode': settings['maintenance_mode'],
                        'maintenance_message': settings['maintenance_message'],
                        'read_only_mode': settings['read_only_mode'],
                        'allow_exports': settings['allow_exports'],
                        'allow_site_reports': settings['allow_site_reports'],
                        'system_notice': settings['system_notice'],
                        'hidden_pages': auth.get_hidden_pages(settings, user),
                        'hidden_page_message': settings['hidden_page_message'],
                    },
                })

            if method == 'POST' and path == '/api/auth/login':
                body = json.loads(read_body(environ).decode('utf-8') or '{}')
                raw_token, user_info = auth.login(store, body.get('username'), body.get('password'))
                cookie_hdr = make_session_cookie(raw_token, secure=is_https)
                return build_response(start_response, {'ok': True, 'user': user_info}, extra_headers=[cookie_hdr])

            if method == 'POST' and path == '/api/auth/logout':
                auth.logout(store, get_cookie_token(environ))
                cookie_hdr = make_session_cookie('', max_age=0, secure=is_https)
                return build_response(start_response, {'ok': True}, extra_headers=[cookie_hdr])

            if path in ('/api/auth/users', '/api/auth/roles', '/api/auth/settings'):
                denied = check_access(environ, user, 'users:manage', write=(method == 'POST'))
                if denied:
                    return build_response(start_response, {'error': denied[1]}, status=denied[0])
                if method == 'GET' and path == '/api/auth/users':
                    return build_response(start_response, {**auth.snapshot(store), 'token': csrf_token})
                if method == 'GET' and path == '/api/auth/settings':
                    snap = auth.snapshot(store)
                    return build_response(start_response, {
                        'settings': auth.get_system_settings(store),
                        'pages_catalog': auth.PAGES_CATALOG,
                        'roles': snap['roles'],
                        'users': snap['users'],
                        'token': csrf_token,
                    })
                body = json.loads(read_body(environ).decode('utf-8'))
                if path == '/api/auth/users':
                    return build_response(start_response, auth.save_user(store, body, actor=user))
                if path == '/api/auth/settings':
                    return build_response(start_response, auth.save_system_settings(store, body))
                return build_response(start_response, auth.save_role(store, body))

            # --- GET API endpoints ---
            if method == 'GET':
                if path == '/api/state':
                    denied = check_access(environ, user, 'sites:read', page='sites')
                    if denied:
                        return build_response(start_response, {'error': denied[1]}, status=denied[0])
                    with store.connect() as db:
                        latest = db.execute('SELECT MAX(start) FROM weeks').fetchone()[0]
                    day = query.get('day') or (
                        str(date.fromisoformat(latest).fromordinal(date.fromisoformat(latest).toordinal() + 6))
                        if latest else date.today().isoformat()
                    )
                    return build_response(start_response, {
                        **store.snapshot(day),
                        'day': day,
                        'token': csrf_token,
                        'application': 'kayan-cloud-v1',
                        'user': user,
                    })

                if path == '/api/works':
                    denied = check_access(environ, user, 'works:read', page='works')
                    if denied:
                        return build_response(start_response, {'error': denied[1]}, status=denied[0])
                    return build_response(start_response, {**work_register.snapshot(store), 'token': csrf_token})

                if path == '/api/fleet' or path.startswith('/api/fleet/export/'):
                    perm = 'fleet:export' if path.startswith('/api/fleet/export/') else 'fleet:read'
                    denied = check_access(environ, user, perm, page='fleet')
                    if denied:
                        return build_response(start_response, {'error': denied[1]}, status=denied[0])
                    result = fleet.snapshot(store, query.get('vehicle'), query.get('start'), query.get('end'))
                    if path == '/api/fleet':
                        return build_response(start_response, {**result, 'token': csrf_token})
                    fmt = path.rsplit('/', 1)[1]
                    if fmt not in ('pdf', 'xlsx'):
                        raise ValueError('صيغة غير مدعومة')
                    content = getattr(fleet_exports, fmt)(result)
                    mime = ('application/pdf' if fmt == 'pdf'
                            else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
                    return build_response(start_response, content, mime,
                                          filename=f'تقرير-صيانة-السيارات-{date.today()}.{fmt}')

                if path == '/api/history':
                    denied = check_access(environ, user, 'history:read', page='history')
                    if denied:
                        return build_response(start_response, {'error': denied[1]}, status=denied[0])
                    return build_response(start_response, store.history())

                if path == '/api/report-data':
                    denied = check_access(environ, user, 'reports:create')
                    if denied:
                        return build_response(start_response, {'error': denied[1]}, status=denied[0])
                    rid = query.get('id')
                    payload = auth.temp_get(store, rid, kind='report') if rid else None
                    if not payload:
                        return build_response(start_response, {'error': 'Report data not found'}, status=404)
                    return build_response(start_response, payload)

                if path.startswith('/api/export/range/'):
                    denied = check_access(environ, user, 'sites:export')
                    if denied:
                        return build_response(start_response, {'error': denied[1]}, status=denied[0])
                    fmt = path.rsplit('/', 1)[1]
                    if fmt not in ('xlsx', 'pdf'):
                        raise ValueError('صيغة غير مدعومة')
                    from_day, to_day = query['from'], query['to']
                    date.fromisoformat(from_day)
                    date.fromisoformat(to_day)
                    rng = store.range_snapshot(
                        from_day, to_day,
                        site_id=query.get('site') or None,
                        owner_id=query.get('owner') or None,
                    )
                    if not rng['rows']:
                        raise ValueError('لا توجد بيانات في النطاق المحدد')
                    fn_base = (f'قوة-المواقع-{from_day}-إلى-{to_day}'
                               if not query.get('site') else f'قوة-موقع-{to_day}')
                    content = exports.range_xlsx(rng) if fmt == 'xlsx' else exports.range_pdf(rng)
                    mime = ('application/pdf' if fmt == 'pdf'
                            else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
                    return build_response(start_response, content, mime, filename=f'{fn_base}.{fmt}')

                if path.startswith('/api/export/'):
                    denied = check_access(environ, user, 'sites:export')
                    if denied:
                        return build_response(start_response, {'error': denied[1]}, status=denied[0])
                    day = query['day']
                    fmt = path.rsplit('/', 1)[1]
                    if fmt not in ('xlsx', 'pdf'):
                        raise ValueError('صيغة غير مدعومة')
                    period = query.get('period', 'weekly')
                    if period not in ('daily', 'weekly'):
                        raise ValueError('نوع التقرير غير مدعوم')
                    if period == 'daily' and not query.get('site'):
                        raise ValueError('اختر موقعًا للتقرير اليومي')
                    snapshot = store.snapshot(day)
                    content = getattr(exports, fmt)(snapshot, day, query.get('site'), query.get('owner'), period=period)
                    mime = ('application/pdf' if fmt == 'pdf'
                            else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
                    if query.get('site'):
                        selected = next(r for r in snapshot['rows'] if r['site_id'] == query['site'])
                        name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '-', selected['site']).strip(' .')[:80]
                        filename = f'{name}-{"يومي" if period == "daily" else "أسبوعي"}-{day}.{fmt}'
                    else:
                        filename = f'kayan-{day}.{fmt}'
                    return build_response(start_response, content, mime, filename=filename)

                return build_response(start_response, {'error': 'غير موجود'}, status=404)

            # --- POST API endpoints ---
            if method == 'POST':
                if path in ('/api/import/preview', '/api/restore'):
                    perm = 'backup:manage' if path == '/api/restore' else 'sites:manage'
                    denied = check_access(environ, user, perm, write=True)
                    if denied:
                        return build_response(start_response, {'error': denied[1]}, status=denied[0])
                    raw = read_body(environ)
                    suffix = '.xlsx' if path.endswith('preview') else '.sqlite3'
                    target = uploads / f'{uuid.uuid4().hex}{suffix}'
                    target.write_bytes(raw)
                    try:
                        if path == '/api/import/preview':
                            p = preview(target)
                            plan = store.import_plan(p, fingerprint(target))
                            pid = auth.temp_put(store, 'import_plan', plan)
                            return build_response(start_response, {**plan, 'preview_id': pid})
                        store.restore(target, backups)
                        return build_response(start_response, {'ok': True})
                    finally:
                        target.unlink(missing_ok=True)

                if path == '/api/works/import/preview':
                    denied = check_access(environ, user, 'works:write', write=True)
                    if denied:
                        return build_response(start_response, {'error': denied[1]}, status=denied[0])
                    raw = read_body(environ)
                    target = uploads / f'{uuid.uuid4().hex}.xlsx'
                    target.write_bytes(raw)
                    try:
                        return build_response(start_response, work_register.import_preview(store, target))
                    finally:
                        target.unlink(missing_ok=True)

                if path == '/api/works/export/html':
                    denied = check_access(environ, user, 'works:export', write=True)
                    if denied:
                        return build_response(start_response, {'error': denied[1]}, status=denied[0])
                    data = json.loads(read_body(environ).decode('utf-8'))
                    return build_response(start_response, {
                        'html': work_exports.build_html(
                            work_register.snapshot(store),
                            data.get('row_ids'), data.get('column_ids'), data.get('title'),
                        )
                    })

                if path == '/api/works/export/pdf':
                    denied = check_access(environ, user, 'works:export', write=True)
                    if denied:
                        return build_response(start_response, {'error': denied[1]}, status=denied[0])
                    data = json.loads(read_body(environ).decode('utf-8'))
                    snap = work_register.snapshot(store)
                    try:
                        pdf_bytes = work_exports.pdf(snap, data.get('row_ids'), data.get('column_ids'), data.get('title'))
                        return build_response(start_response, pdf_bytes, 'application/pdf',
                                              filename=f'جدول-الأعمال-{date.today()}.pdf')
                    except ImportError:
                        html_doc = work_exports.build_html(snap, data.get('row_ids'), data.get('column_ids'), data.get('title'))
                        return build_response(start_response, html_doc.encode('utf-8'),
                                              'text/html; charset=utf-8',
                                              extra_headers=[('X-Kayan-Print-Fallback', '1')])

                if path == '/api/works/export/xlsx':
                    denied = check_access(environ, user, 'works:export', write=True)
                    if denied:
                        return build_response(start_response, {'error': denied[1]}, status=denied[0])
                    data = json.loads(read_body(environ).decode('utf-8'))
                    xlsx_bytes = work_exports.xlsx(
                        work_register.snapshot(store),
                        data.get('row_ids'), data.get('column_ids'), data.get('title'),
                    )
                    return build_response(
                        start_response, xlsx_bytes,
                        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                        filename=f'جدول-الأعمال-{date.today()}.xlsx',
                    )

                if path == '/api/export/site-report':
                    denied = check_access(environ, user, 'reports:create', write=True)
                    if denied:
                        return build_response(start_response, {'error': denied[1]}, status=denied[0])
                    data = json.loads(read_body(environ).decode('utf-8'))
                    try:
                        from playwright.sync_api import sync_playwright
                        report_id = auth.temp_put(store, 'report', data)
                        host = environ.get('HTTP_HOST', '127.0.0.1:8765')
                        scheme = 'https' if is_https else 'http'
                        url = f'{scheme}://{host}/report-template.html?id={report_id}'
                        with sync_playwright() as p:
                            browser = p.chromium.launch()
                            page = browser.new_page()
                            page.goto(url, wait_until='networkidle')
                            page.wait_for_timeout(400)
                            pdf_bytes = page.pdf(format='A4', print_background=True,
                                                 margin={'top': '0', 'bottom': '0', 'left': '0', 'right': '0'})
                            browser.close()
                        return build_response(
                            start_response, pdf_bytes, 'application/pdf',
                            filename=f'تقرير-موقع-{data.get("site_name", "بدون-اسم")}-{data.get("date", date.today().isoformat())}.pdf',
                        )
                    except ImportError:
                        html_doc = _render_site_report_html(data)
                        return build_response(start_response, html_doc.encode('utf-8'),
                                              'text/html; charset=utf-8',
                                              extra_headers=[('X-Kayan-Print-Fallback', '1')])

                perm_map = {
                    '/api/save': 'sites:write',
                    '/api/reorder': 'sites:write',
                    '/api/manage': 'sites:manage',
                    '/api/import/commit': 'sites:manage',
                    '/api/fleet': 'fleet:write',
                    '/api/works': 'works:write',
                    '/api/works/import/commit': 'works:write',
                    '/api/backup': 'backup:manage',
                }
                if path not in perm_map:
                    return build_response(start_response, {'error': 'غير موجود'}, status=404)
                denied = check_access(environ, user, perm_map[path], write=True)
                if denied:
                    return build_response(start_response, {'error': denied[1]}, status=denied[0])

                data = json.loads(read_body(environ).decode('utf-8') or '{}')
                if path == '/api/save':
                    return build_response(start_response, store.save(data['day'], data['changes'], data['revision']))
                if path == '/api/reorder':
                    return build_response(start_response, store.reorder_rows(data['day'], data['site_id'], data['row_ids'], data['revision']))
                if path == '/api/manage':
                    store.manage(data)
                    return build_response(start_response, {'ok': True})
                if path == '/api/import/commit':
                    plan = auth.temp_get(store, data['preview_id'], kind='import_plan', delete=True)
                    if not plan:
                        raise ValueError('انتهت صلاحية مراجعة الاستيراد؛ ارفع الملف مرة أخرى')
                    store.commit_import(plan, bool(data.get('overwrite')))
                    return build_response(start_response, {'ok': True})
                if path == '/api/fleet':
                    return build_response(start_response, fleet.mutate(store, data))
                if path == '/api/works':
                    return build_response(start_response, work_register.mutate(store, data))
                if path == '/api/works/import/commit':
                    return build_response(start_response, work_register.import_commit(store, data))
                if path == '/api/backup':
                    backup_path = store.backup(backups)
                    raw = backup_path.read_bytes()
                    if store.is_postgres:
                        backup_path.unlink(missing_ok=True)
                    return build_response(start_response, raw, 'application/octet-stream', filename=backup_path.name)

            return build_response(start_response, {'error': 'غير موجود'}, status=404)
        except (*DB_ERRORS, ValueError, KeyError, zipfile.BadZipFile) as exc:
            return build_response(start_response, {'error': str(exc)}, status=400)
        except Exception as exc:
            return build_response(start_response, {'error': f'خطأ داخلي: {exc}'}, status=500)

    return wsgi_app
