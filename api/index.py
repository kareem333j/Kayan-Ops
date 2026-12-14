"""Vercel Serverless WSGI entrypoint with lazy initialization and clear error reporting."""
from pathlib import Path
import sys
from threading import Lock
from time import perf_counter
import traceback

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.wsgi_app import create_wsgi_app, static_response

_CACHED_APP = None
_INIT_LOCK = Lock()


def app(environ, start_response):
    global _CACHED_APP
    started = perf_counter()
    try:
        if _CACHED_APP is None:
            public = static_response(environ, start_response)
            if public is not None:
                return public
            with _INIT_LOCK:
                if _CACHED_APP is None:
                    _CACHED_APP = create_wsgi_app(seed=False)
        ready = perf_counter()

        def timed_response(status, headers, exc_info=None):
            timing = (f'init;dur={(ready - started) * 1000:.1f}, '
                      f'app;dur={(perf_counter() - ready) * 1000:.1f}')
            headers.append(('Server-Timing', timing))
            if exc_info is None:
                return start_response(status, headers)
            return start_response(status, headers, exc_info)

        return _CACHED_APP(environ, timed_response)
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
