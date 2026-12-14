"""Vercel Serverless WSGI entrypoint with lazy initialization and clear error reporting."""
from pathlib import Path
import sys
import traceback

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.wsgi_app import create_wsgi_app

_CACHED_APP = None


def app(environ, start_response):
    global _CACHED_APP
    try:
        if _CACHED_APP is None:
            _CACHED_APP = create_wsgi_app(seed=False)
        return _CACHED_APP(environ, start_response)
    except Exception as exc:
        traceback.print_exc()
        body = (
            '<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8">'
            '<body style="font-family:Tahoma,Arial,sans-serif;padding:40px;background:#f3f5f8;color:#182b38">'
            '<div style="max-width:640px;margin:auto;background:#fff;padding:24px;border:1px solid #dbe3ea;border-radius:8px">'
            '<h2 style="margin-top:0;color:#b43232">تعذر تشغيل النظام</h2>'
            f'<p>{exc}</p>'
            '</div></body></html>'
        ).encode('utf-8')
        start_response('500 Internal Server Error', [
            ('Content-Type', 'text/html; charset=utf-8'),
            ('Content-Length', str(len(body))),
        ])
        return [body]
