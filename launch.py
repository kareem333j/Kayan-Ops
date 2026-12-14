"""Start the local server in the background and open its browser page."""
from pathlib import Path
import json
import subprocess
import sys
import time
import urllib.request
import webbrowser
import socket

root = Path(__file__).resolve().parent
port = 8765
url = f'http://127.0.0.1:{port}'
def running(address=None):
    try:
        with urllib.request.urlopen((address or url)+'/api/state',timeout=1) as response:
            return json.load(response).get('application') == 'kayan-local-v1'
    except Exception:
        return False

for candidate in range(8765,8776):
    address=f'http://127.0.0.1:{candidate}'
    if running(address):
        port=candidate;url=address
        break
else:
    for candidate in range(8765,8776):
        try:
            with socket.socket() as probe:probe.bind(('127.0.0.1',candidate))
            port=candidate;url=f'http://127.0.0.1:{port}'
            break
        except OSError:
            continue
    else:raise SystemExit('No free local port between 8765 and 8775')

if not running():
    (root/'data').mkdir(exist_ok=True)
    log = open(root/'data'/'server.log','a',encoding='utf-8')
    subprocess.Popen([str(root/'.venv'/'Scripts'/'python.exe'),'-X','utf8',str(root/'app.py'),'--port',str(port)],cwd=root,stdout=log,stderr=log,
                     creationflags=subprocess.CREATE_NO_WINDOW if sys.platform=='win32' else 0)
    for _ in range(50):
        if running():
            break
        time.sleep(.2)
    else:
        raise SystemExit('Unable to start. See data/server.log')
webbrowser.open(url)
