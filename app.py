"""Loopback-only local application. Run with .venv/Scripts/python app.py."""
from datetime import date
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs, quote
import argparse
import hashlib
import json
import mimetypes
import re
import secrets
import sqlite3
import tempfile
import uuid
import traceback
import zipfile
from core.store import Store, fingerprint
from core.import_preview import preview
from core import exports
from core import fleet, fleet_exports
from core import work_register, work_exports

ROOT = Path(__file__).resolve().parent


def create_server(port=8765, data_dir=None, seed=True):
    data_dir = Path(data_dir or ROOT / 'data')
    store = Store(data_dir / 'kayan.sqlite3')
    backups = data_dir / 'backups'
    uploads = data_dir / 'uploads'
    uploads.mkdir(exist_ok=True)
    with store.connect() as db:
        empty = not db.execute('SELECT 1 FROM weeks').fetchone()
    initial = None
    if empty and seed:
        sources = list(ROOT.glob('*.xlsx'))
        if len(sources) == 1:
            initial = preview(sources[0])
            store.commit_import(store.import_plan(initial, fingerprint(sources[0])))
    if not empty:
        backups.mkdir(exist_ok=True)
        if not list(backups.glob('kayan-' + date.today().strftime('%Y%m%d') + '-*.sqlite3')):
            store.backup(backups)
    token = secrets.token_urlsafe(32)
    plans = {}
    temp_reports = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            print('%s %s' % (self.log_date_time_string(), format % args))

        def send(self, data, content_type='application/json; charset=utf-8', status=200, filename=None):
            if not isinstance(data, bytes):
                data = json.dumps(data, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self' 'unsafe-inline' 'unsafe-eval'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' data: https://fonts.gstatic.com; img-src 'self' data:; object-src 'none'; frame-ancestors 'self'")
            if filename:
                fallback = filename if filename.isascii() else 'kayan-report.'+filename.rsplit('.',1)[-1]
                self.send_header('Content-Disposition', f'attachment; filename="{fallback}"; filename*=UTF-8\'\'{quote(filename)}')
            self.end_headers()
            self.wfile.write(data)

        def allowed(self, write=False):
            port = self.server.server_port

            expected = {
                f'127.0.0.1:{port}',
                f'localhost:{port}',
                f'192.168.1.38:{port}',
            }

            if self.headers.get('Host') not in expected:
                self.send({'error': 'طلب غير مسموح'}, status=403)
                return False

            origin = self.headers.get('Origin')
            allowed_origins = {'http://' + h for h in expected}

            if origin and origin not in allowed_origins:
                self.send({'error': 'مصدر الطلب غير مسموح'}, status=403)
                return False

            if write and not secrets.compare_digest(
                self.headers.get('X-Kayan-Token', ''), token
            ):
                self.send({'error': 'أعد تحميل الصفحة قبل الحفظ'}, status=403)
                return False

            return True

        def do_GET(self):
            if not self.allowed():
                return
            try:
                parsed = urlparse(self.path)
                query = {k:v[0] for k,v in parse_qs(parsed.query).items()}
                if parsed.path == '/api/state':
                    day = query.get('day') or date.today().isoformat()
                    self.send({**store.snapshot(day), 'day':day, 'token':token, 'application':'kayan-local-v1'})
                elif parsed.path == '/api/works':
                    self.send({**work_register.snapshot(store),'token':token})
                elif parsed.path == '/api/fleet' or parsed.path.startswith('/api/fleet/export/'):
                    result = fleet.snapshot(store,query.get('vehicle'),query.get('start'),query.get('end'))
                    if parsed.path == '/api/fleet':
                        self.send({**result,'token':token})
                    else:
                        fmt = parsed.path.rsplit('/',1)[1]
                        if fmt not in ('pdf','xlsx'):
                            raise ValueError('صيغة غير مدعومة')
                        content = getattr(fleet_exports,fmt)(result)
                        mime = 'application/pdf' if fmt=='pdf' else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                        self.send(content,mime,filename=f'تقرير-صيانة-السيارات-{date.today()}.{fmt}')
                elif parsed.path == '/api/history':
                    self.send(store.history())
                elif parsed.path == '/api/report-data':
                    report_id = query.get('id')
                    if report_id in temp_reports:
                        self.send(temp_reports[report_id])
                    else:
                        self.send({'error': 'Report data not found'}, status=404)
                elif parsed.path.startswith('/api/export/range/'):
                    fmt = parsed.path.rsplit('/', 1)[1]
                    if fmt not in ('xlsx', 'pdf'):
                        raise ValueError('صيغة غير مدعومة')
                    from_day = query['from']
                    to_day   = query['to']
                    date.fromisoformat(from_day)
                    date.fromisoformat(to_day)
                    rng = store.range_snapshot(
                        from_day, to_day,
                        site_id=query.get('site') or None,
                        owner_id=query.get('owner') or None,
                    )
                    if not rng['rows']:
                        raise ValueError('لا توجد بيانات في النطاق المحدد')
                    totals = query.get('summary') == 'contractors'
                    if totals and fmt != 'pdf':
                        raise ValueError('طباعة الإجمالي متاحة بصيغة PDF')
                    fn_base = (f"إجمالي-المقاولين-{from_day}-إلى-{to_day}" if totals else
                               f"قوة-المواقع-{from_day}-إلى-{to_day}"
                               if not query.get('site') else
                               f"قوة-موقع-{to_day}")
                    if fmt == 'xlsx':
                        data = exports.range_xlsx(rng)
                        mime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                    else:
                        data = exports.range_report_pdf(rng, totals, query.get('period'))
                        mime = 'application/pdf'
                    self.send(data, mime, filename=f'{fn_base}.{fmt}')
                elif parsed.path.startswith('/api/export/'):
                    day = query['day']
                    fmt = parsed.path.rsplit('/',1)[1]
                    if fmt not in ('xlsx','pdf'):
                        raise ValueError('صيغة غير مدعومة')
                    period = query.get('period','weekly')
                    if period not in ('daily','weekly'):
                        raise ValueError('نوع التقرير غير مدعوم')
                    if period=='daily' and not query.get('site'):
                        raise ValueError('اختر موقعًا للتقرير اليومي')
                    snapshot = store.snapshot(day)
                    data = getattr(exports,fmt)(snapshot,day,query.get('site'),query.get('owner'),period=period)
                    mime = 'application/pdf' if fmt == 'pdf' else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                    if query.get('site'):
                        selected = next(r for r in snapshot['rows'] if r['site_id']==query['site'])
                        name = re.sub(r'[\\/:*?"<>|\x00-\x1f]','-',selected['site']).strip(' .')[:80]
                        filename = f'{name}-{"يومي" if period=="daily" else "أسبوعي"}-{day}.{fmt}'
                    else:
                        filename = f'kayan-{day}.{fmt}'
                    self.send(data,mime,filename=filename)
                elif parsed.path == '/api/auth/me':
                    self.send({'authenticated': False, 'require_auth': False, 'user': None})
                elif parsed.path in ('/','/app.js','/auth.js','/fleet.js','/works.js','/works.css','/site-reports.js','/style.css','/favicon.svg', '/report-template.html'):
                    name = 'index.html' if parsed.path=='/' else parsed.path[1:]
                    self.send((ROOT/'web'/name).read_bytes(),mimetypes.guess_type(name)[0] or 'text/plain')
                elif parsed.path.startswith('/assets/'):
                    asset_file = ROOT / parsed.path[1:]
                    if asset_file.exists():
                        self.send(asset_file.read_bytes(), mimetypes.guess_type(asset_file.name)[0] or 'application/octet-stream')
                    else:
                        self.send({'error': 'Not found'}, status=404)
                else:
                    self.send({'error':'غير موجود'},status=404)
            except (ValueError,KeyError,sqlite3.Error,zipfile.BadZipFile) as exc:
                self.send({'error':str(exc)},status=400)
            except Exception:
                traceback.print_exc()
                self.send({'error':'حدث خطأ. بياناتك محفوظة؛ راجع سجل التشغيل.'},status=500)

        def do_POST(self):
            if not self.allowed(True):
                return
            try:
                length = int(self.headers.get('Content-Length','0'))
                if not 0 < length <= 20*1024*1024:
                    raise ValueError('حجم الطلب غير صالح أو يتجاوز 20 MB')
                body = self.rfile.read(length)
                path = urlparse(self.path).path
                if path in ('/api/import/preview','/api/restore'):
                    suffix = '.xlsx' if path.endswith('preview') else '.sqlite3'
                    with tempfile.NamedTemporaryFile(dir=uploads,suffix=suffix,delete=False) as f:
                        f.write(body)
                        temp = Path(f.name)
                    try:
                        if path.endswith('preview'):
                            result = store.import_plan(preview(temp),hashlib.sha256(body).hexdigest())
                            key = secrets.token_urlsafe(24)
                            if len(plans)>=5:
                                plans.pop(next(iter(plans)))
                            plans[key] = result
                            self.send({**result,'preview_id':key})
                        else:
                            store.restore(temp,backups)
                            plans.clear()
                            self.send({'ok':True})
                    finally:
                        temp.unlink(missing_ok=True)
                    return
                data = json.loads(body)
                if path == '/api/works':
                    self.send({'ok':True,'id':work_register.mutate(store,data)})
                    return
                elif path.startswith('/api/works/export/'):
                    fmt=path.rsplit('/',1)[1]
                    if fmt not in ('xlsx','pdf','html'):raise ValueError('صيغة غير مدعومة')
                    report=work_register.report(store,data)
                    content=getattr(work_exports,fmt)(report)
                    mime={'xlsx':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','pdf':'application/pdf','html':'text/html; charset=utf-8'}[fmt]
                    self.send(content,mime,filename=None if fmt=='html' else f'جدول-الأعمال-{report["printed"]}.{fmt}')
                    return
                elif path == '/api/fleet':
                    self.send({'ok':True,'id':fleet.mutate(store,data)})
                    return
                elif path == '/api/export/site-report':
                    images = data.get('images', [])
                    if not isinstance(images, list) or len(images) > 6:
                        raise ValueError('يسمح بإرفاق 6 صور كحد أقصى')
                    if any(not isinstance(image, str) or not image.startswith('data:image/') for image in images):
                        raise ValueError('إحدى الصور المرفقة غير صالحة')
                    report_id = str(uuid.uuid4())
                    temp_reports[report_id] = data
                    try:
                        from playwright.sync_api import sync_playwright
                        with sync_playwright() as p:
                            browser = p.chromium.launch(headless=True)
                            page = browser.new_page(viewport={'width': 794, 'height': 1123, 'device_scale_factor': 1})
                            page.goto(f'http://127.0.0.1:{self.server.server_port}/report-template.html?id={report_id}', wait_until='domcontentloaded', timeout=30000)
                            page.wait_for_function('window.REPORT_READY === true', timeout=15000)
                            page.evaluate('document.fonts.ready')
                            pdf_bytes = page.pdf(
                                format='A4',
                                print_background=True,
                                prefer_css_page_size=True,
                                margin={'top': '0', 'right': '0', 'bottom': '0', 'left': '0'},
                                page_ranges='1'
                            )
                            browser.close()
                    finally:
                        temp_reports.pop(report_id, None)
                    self.send(pdf_bytes, 'application/pdf', filename=f'تقرير-موقع-{data.get("site_name", "بدون-اسم")}-{data.get("date", date.today().isoformat())}.pdf')
                    return
                elif path == '/api/save':
                    store.save(data['day'],data['changes'],data['revision'])
                elif path == '/api/rows/reorder':
                    self.send(store.reorder_rows(data['day'],data['site_id'],data['row_ids'],data['revision']))
                    return
                elif path == '/api/manage':
                    store.manage(data)
                elif path == '/api/week':
                    store.ensure_week(data['day'])
                elif path == '/api/import/commit':
                    plan = plans.get(data['preview_id'])
                    if not plan:
                        raise ValueError('المعاينة انتهت. ارفع الملف مرة أخرى.')
                    store.backup(backups)
                    store.commit_import(plan,data.get('overwrite') is True)
                    plans.pop(data['preview_id'],None)
                elif path == '/api/backup':
                    file = store.backup(backups)
                    self.send(file.read_bytes(),'application/octet-stream',filename=file.name)
                    return
                else:
                    raise ValueError('عملية غير مدعومة')
                self.send({'ok':True})
            except (ValueError,KeyError,sqlite3.Error,zipfile.BadZipFile) as exc:
                self.send({'error':str(exc)},status=400)
            except Exception:
                traceback.print_exc()
                self.send({'error':'تعذر إتمام العملية؛ لم يتم اعتماد التغييرات.'},status=500)

    server = ThreadingHTTPServer(('0.0.0.0', port), Handler)
    server.store = store
    return server


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--data-dir')
    parser.add_argument('--no-seed',action='store_true')
    args = parser.parse_args()
    server = create_server(args.port,args.data_dir,not args.no_seed)
    print(f'Kayan local: http://127.0.0.1:{server.server_port}',flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
