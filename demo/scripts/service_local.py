"""
The requests of every day and the ways they fail, against a supplier that runs
here: a key in a header, a list, a POST, and then no answer, too many requests,
a wrong key.

    uv run scripts/service_local.py

No network and no account. The requests are declared in
demo/plugins/demo_services/services.yaml, the key is in secrets.example.
"""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

PORT = 8399
KEY = 'demo-key'
STOCK = [{'partNumber': 'CP-A4-80', 'title': 'Copy paper A4', 'quantity': 120, 'prices': [{'amount': 4.1}]},
         {'partNumber': 'PN-BLUE', 'title': 'Blue pen', 'quantity': 0, 'prices': []}]


class Supplier(BaseHTTPRequestHandler):
    key = KEY

    def do_GET(self):
        url = urlsplit(self.path)
        if self.headers.get('X-Api-Key') != Supplier.key:
            return self.answer(401, {'error': 'unknown key'})
        if url.path == '/v1/stock':
            text = parse_qs(url.query).get('q', [''])[0].lower()
            return self.answer(200, {'result': {'items': [p for p in STOCK if text in p['title'].lower()]}})
        part = url.path.rsplit('/', 1)[1]
        if part == 'SLOW':
            time.sleep(3)
        if part == 'BUSY':
            return self.answer(429, {})
        found = next((p for p in STOCK if p['partNumber'] == part), None)
        return self.answer(200, found) if found else self.answer(404, {})

    def do_POST(self):
        if self.headers.get('X-Api-Key') != Supplier.key:
            return self.answer(401, {'error': 'unknown key'})
        order = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        return self.answer(201, {'order': 'ORD-1', 'lines': order['lines']})

    def answer(self, status, data):
        body = json.dumps(data).encode()
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass                    # who asked did not wait

    def log_message(self, *args):
        pass


server = ThreadingHTTPServer(('127.0.0.1', PORT), Supplier)
server.daemon_threads = True
threading.Thread(target=server.serve_forever, daemon=True).start()

from _app import call                                                   # noqa: E402

call('supplier_stock', text='paper')
call('supplier_stock', text='nothing like this')
call('supplier_order', code='CP-A4-80', qty=5)
call('supplier_part', code='PN-BLUE')

print('\nWhat goes wrong:')
call('supplier_part', code='MISSING')
call('supplier_part')                   # a value is not there: nothing leaves
call('supplier_part', code='BUSY')
call('supplier_part', code='SLOW')
Supplier.key = 'another'
call('supplier_part', code='PN-BLUE')
server.shutdown()
server.server_close()
call('supplier_part', code='PN-BLUE')
