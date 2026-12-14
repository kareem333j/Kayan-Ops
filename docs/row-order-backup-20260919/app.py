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
import traceback
import zipfile
from core.store import Store, fingerprint
from core.import_preview import preview
from core import exports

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
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'")
            if filename:
                fallback = filename if filename.isascii() else 'kayan-report.'+filename.rsplit('.',1)[-1]
                self.send_header('Content-Disposition', f'attachment; filename="{fallback}"; filename*=UTF-8\'\'{quote(filename)}')
            self.end_headers()
            self.wfile.write(data)

        def allowed(self, write=False):
            expected = {f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}'}
            if self.headers.get('Host') not in expected:
                self.send({'error':'طلب غير مسموح'},status=403)
                return False
            origin = self.headers.get('Origin')
            if origin and origin not in {'http://' + h for h in expected}:
                self.send({'error':'مصدر الطلب غير مسموح'},status=403)
                return False
            if write and not secrets.compare_digest(self.headers.get('X-Kayan-Token',''),token):
                self.send({'error':'أعد تحميل الصفحة قبل الحفظ'},status=403)
                return False
            return True

        def do_GET(self):
            if not self.allowed():
                return
            try:
                parsed = urlparse(self.path)
                query = {k:v[0] for k,v in parse_qs(parsed.query).items()}
                if parsed.path == '/api/state':
                    with store.connect() as db:
                        latest = db.execute('SELECT MAX(start) FROM weeks').fetchone()[0]
                    day = query.get('day') or (str(date.fromisoformat(latest).fromordinal(date.fromisoformat(latest).toordinal()+6)) if latest else date.today().isoformat())
                    self.send({**store.snapshot(day), 'day':day, 'token':token, 'application':'kayan-local-v1'})
                elif parsed.path == '/api/history':
                    self.send(store.history())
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
                elif parsed.path in ('/','/app.js','/style.css','/favicon.svg'):
                    name = 'index.html' if parsed.path=='/' else parsed.path[1:]
                    self.send((ROOT/'web'/name).read_bytes(),mimetypes.guess_type(name)[0] or 'text/plain')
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
                if path == '/api/save':
                    store.save(data['day'],data['changes'],data['revision'])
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

    server = ThreadingHTTPServer(('127.0.0.1',port),Handler)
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
