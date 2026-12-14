"""Exercise the HTTP save path using an isolated database and ephemeral port."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app import create_server


class ApiTests(unittest.TestCase):
    def test_save_persists_and_rejects_stale_or_unauthorized_requests(self):
        with TemporaryDirectory() as temp:
            server = create_server(0, Path(temp))
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            base = f'http://127.0.0.1:{server.server_port}'

            def state():
                with urlopen(base+'/api/state?day=2026-08-13') as response:
                    return json.load(response)

            def save(payload, token):
                request = Request(base+'/api/save', data=json.dumps(payload).encode(),
                                  headers={'Content-Type':'application/json', 'X-Kayan-Token':token})
                with urlopen(request) as response:
                    return json.load(response)

            try:
                snapshot = state()
                payload = {'day':'2026-08-13', 'revision':snapshot['revision'],
                           'changes':[{'id':snapshot['rows'][0]['id'], 'value':25}]}
                with self.assertRaises(HTTPError) as denied:
                    save(payload, 'invalid')
                self.assertEqual(denied.exception.code, 403)
                denied.exception.close()
                self.assertTrue(save(payload, snapshot['token'])['ok'])
                self.assertEqual(state()['rows'][0]['values'][6],25)
                with self.assertRaises(HTTPError) as stale:
                    save(payload, snapshot['token'])
                self.assertEqual(stale.exception.code,400)
                stale.exception.close()
            finally:
                server.shutdown()
                server.server_close()
                worker.join()

            restarted = create_server(0, Path(temp), seed=False)
            try:
                self.assertEqual(restarted.store.snapshot('2026-08-13')['rows'][0]['values'][6],25)
            finally:
                restarted.server_close()
