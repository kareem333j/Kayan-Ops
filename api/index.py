"""Vercel Serverless WSGI entrypoint."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.wsgi_app import create_wsgi_app

app = create_wsgi_app(seed=False)
