"""
The application the tests of the plugin share, and the service it asks.

One application for the whole run: the modules of a plugin are imported once
per process, and what they register belongs to the first that loads them.
"""
import importlib.util
import io
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

import pytest
import yaml

import kitebase.plugins
import kitebase.server_utils as srv
import kitebase.source
import kitebase.utils
from kitebase.transforms import hash_password

COMMONS = Path(__file__).resolve().parents[2]

BENCH_MODEL = {'tables': {
    'Part': {'name': 'parts', 'columns': [
        {'name': 'id', 'type': 'ID'},
        {'name': 'code', 'type': 'String', 'length': 20},
        {'name': 'title', 'type': 'String', 'length': 60}]},
    'Vault': {'name': 'vaults', 'columns': [
        {'name': 'id', 'type': 'ID'},
        {'name': 'title', 'type': 'String', 'length': 60}]},
}}

BENCH_ACL = {'permissions': {'bench.use': {'label': 'Use'}},
             'roles': {'bench.terminal': {'grants': ['Part.read', 'bench.use']}}}


def by(table, column):
    return {'format': 'records', 'query': {
        'table': table, 'select': ['title'], 'limit': 1,
        'filters': {'conditions': [{column: '$param1'}]}}}


PAID = {'method': 'POST', 'operation': 'bench_total',
        'params': {'a': '$order.lines.0.qty', 'b': 2, 'note': '$order.note?'}}

# secrets/gateways.yaml: the shop changes its key, so it has two; one user is gone
CALLERS = {'shop': {'desk': ['the-new-key-of-the-shop', 'the-old-key-of-the-shop'],
                    'nobody': 'the-key-of-who-left'},
           'bearer': {'desk': 'the-key-of-the-bearer'},
           'hooks': {'desk': 'the-secret-of-the-hooks'}, 'plainhooks': {'desk': 'the-plain-secret'}}

GATEWAYS = {'gateways': {
    'terminals': {'prefix': '/api/v1', 'routes': {
        'part': {'operation': 'query', 'params': by('Part', 'code'), 'value': 'title'},
        'vault': {'operation': 'query', 'params': by('Vault', 'title'), 'value': 'title'},
        'total': {'method': 'POST', 'operation': 'bench_total', 'params': {'a': '$a', 'b': 2}},
        'broken': {'operation': 'bench_broken'},
        'size': {'method': 'POST', 'operation': 'bench_size',
                 'params': {'file': '$file', 'note': '$note?'}},
        'sheet': {'operation': 'bench_sheet', 'params': {'name': '$name'}},
        'plain': {'operation': 'bench_sheet', 'reply': 'bench', 'params': {'name': '$name'}},
        'status': {'identity': 'none', 'answer': {'version': '1'}}}},
    'others': {'prefix': '/api/others', 'routes': {
        'part': {'operation': 'query', 'params': by('Part', 'code'), 'value': 'title'}}},
    'shop': {'prefix': '/api/shop', 'identity': 'api_key', 'routes': {
        'part': {'operation': 'query', 'params': by('Part', 'code'), 'value': 'title'},
        'vault': {'operation': 'query', 'params': by('Vault', 'title'), 'value': 'title'}}},
    'bearer': {'prefix': '/api/bearer', 'identity': 'api_key',
               'key': {'header': 'Authorization', 'prefix': 'Bearer'}, 'routes': {
                   'part': {'operation': 'query', 'params': by('Part', 'code'), 'value': 'title'}}},
    'hooks': {'prefix': '/hooks/stamped', 'identity': 'signed_body',
              'signature': {'header': 'X-Signature', 'prefix': 'sha256=', 'timestamp': 'X-Timestamp'},
              'routes': {'paid': PAID}},
    'plainhooks': {'prefix': '/hooks/plain', 'identity': 'signed_body',
                   'signature': {'header': 'X-Mac', 'encoding': 'base64'}, 'routes': {'paid': dict(PAID)}},
    'closed': {'routes': {'status': {'identity': 'none', 'answer': {}}}},
}}

BENCH_ENDPOINTS = '''
import kitebase.context
from kitebase.endpoints import FileResult, endpoint
from kitebase.errors import NotFound
from kitebase.web import WebReply
from gateway.strategies import add_reply

add_reply('bench', lambda result: WebReply('{}', 200, 'application/json'),
          lambda status, message: WebReply('{"said": %d}' % status, 200, 'application/json'))


@endpoint('bench_size', access='bench.use')
def bench_size(data):
    return {'status': 'success', 'data': len(data['file'].read(100)),
            'message': f"{data['file'].filename} {data['note']}"}


@endpoint('bench_sheet', access='bench.use')
def bench_sheet(data):
    if data['name'] == 'none':
        raise NotFound('no such sheet')
    return FileResult(b'\\x00the sheet', data['name'], 'application/x-sheet')


@endpoint('bench_total', access='bench.use')
def bench_total(data):
    who = kitebase.context.current()['username']
    return {'status': 'success', 'data': int(data['a']) + data['b'], 'message': f'for {who}{data.get("note") or ""}'}


@endpoint('bench_broken', access='bench.use')
def bench_broken(data):
    raise RuntimeError('the inside of the server')
'''


# ── A supplier with an API of its own ────────────────────────────────────────

KEY = 'the-key-of-the-supplier'


def services(url):
    return {'services': {
        'supplier': {
            'label': 'The supplier', 'url': f'{url}/v2/', 'timeout': 0.5,
            'headers': {'User-Agent': 'bench/1.0'},
            'key': {'header': 'Authorization', 'prefix': 'Bearer'},
            'requests': {
                'supplier_part': {
                    'access': 'bench.use', 'path': '/parts/{code}',
                    'columns': {'code': 'partNumber', 'price': 'prices.0.amount', 'none': 'a.b'}},
                'supplier_stock': {
                    'access': 'bench.use', 'path': '/stock', 'rows': 'result.items',
                    'query': {'site': '$site', 'open': True, 'note': '$note?'},
                    'columns': {'code': 'pn', 'qty': 'q'}},
                'supplier_order': {
                    'access': 'bench.use', 'method': 'POST', 'path': '/orders',
                    'body': {'lines': [{'part': '$code', 'qty': '$qty'}], 'kind': 'web'}},
                'supplier_secret': {'access': 'bench.other', 'path': '/parts/A1'},
                'supplier_answer': {'access': 'bench.use', 'path': '/answer/{kind}'}}},
        'open': {
            'url': url, 'key': {'query': 'apikey'},
            'requests': {'open_echo': {'access': 'bench.use', 'path': '/echo'}}},
    }}


class Vendor(BaseHTTPRequestHandler):
    """Answers what the path asks, and keeps what it was asked."""

    asked = []
    failing = 0             # how many times /answer/tired fails before it answers

    def _handle(self):
        url = urlsplit(self.path)
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        Vendor.asked.append({'method': self.command, 'path': url.path, 'query': dict(parse_qsl(url.query)),
                             'headers': dict(self.headers), 'body': json.loads(body) if body else None})
        last = unquote(url.path.rsplit('/', 1)[1])
        if '/parts/' in url.path:
            return self._json({'partNumber': last, 'prices': [{'amount': 1.5}], 'status': 'active'})
        if url.path.endswith('/stock'):
            return self._json({'result': {'items': [{'pn': 'A1', 'q': 3, 'x': 0}, {'pn': 'B2', 'q': 0}]}})
        if url.path.endswith('/orders'):
            return self._json({'status': 'accepted', 'id': 7}, 201)
        if last == 'echo':
            return self._json({'ok': True})
        if last == 'slow':
            time.sleep(1)
            return self._json({})
        if last == 'tired':
            Vendor.failing -= 1
            return self._json({'ok': True}, 503 if Vendor.failing >= 0 else 200)
        if last in ('moved', 'away'):
            self.send_response(302)
            self.send_header('Location', '/v2/parts/A1' if last == 'moved'
                             else f'http://127.0.0.1:{self.server.server_port}/v2/parts/A1')
            self.send_header('Content-Length', '0')
            return self.end_headers()
        if last == 'page':
            return self._send(b'<html>', 200, 'text/html')
        if last == 'empty':
            return self._send(b'', 200, 'application/json')
        return self._json({'reason': 'the inside of the supplier'}, int(last))

    do_GET = do_POST = _handle

    def _json(self, data, status=200):
        self._send(json.dumps(data).encode(), status, 'application/json')

    def _send(self, body, status, mime):
        try:
            self.send_response(status)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass                    # who asked did not wait

    def log_message(self, *args):
        pass


@pytest.fixture(scope='session')
def vendor():
    server = ThreadingHTTPServer(('127.0.0.1', 0), Vendor)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    server.url = f'http://localhost:{server.server_port}'
    server.handler = Vendor
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture(scope='session')
def app(tmp_path_factory, vendor):
    root = tmp_path_factory.mktemp('gateway')
    bench = root / 'plugins' / 'bench'
    bench.mkdir(parents=True)
    for name, content in {'config': {'name': 'bench', 'depends_on': ['gateway', 'acl', 'users']},
                          'model': BENCH_MODEL, 'acl': BENCH_ACL, 'gateways': GATEWAYS, 'services': services(vendor.url)}.items():
        (bench / f'{name}.yaml').write_text(yaml.safe_dump(content), encoding='utf-8')
    (root / 'secrets').mkdir()
    (root / 'secrets' / 'gateways.yaml').write_text(yaml.safe_dump(CALLERS), encoding='utf-8')
    (bench / 'endpoints.py').write_text(BENCH_ENDPOINTS, encoding='utf-8')
    (root / 'config.yaml').write_text(yaml.safe_dump({
        'name': 'bench',
        'plugins': [{'path': str(COMMONS), 'include': ['users', 'acl', 'gateway']}, 'plugins'],
        'db_engine': f'sqlite:///{root / "bench.sqlite"}',
        'authentication': {'user_table': 'User', 'username_field': 'username',
                           'password_field': 'password',
                           'context_fields': ['id', 'is_active', 'is_admin']},
    }), encoding='utf-8')
    cwd = os.getcwd()
    os.chdir(root)
    try:
        db = kitebase.utils.get_app().declare('config.yaml')
        kitebase.source.Generator(db).generate(filename='bench_model.py')
        spec = importlib.util.spec_from_file_location('gateway_bench_model', root / 'bench_model.py')
        model = importlib.util.module_from_spec(spec)
        sys.modules['gateway_bench_model'] = model
        spec.loader.exec_module(model)
        db.initialize_db(db.plugins.config['db_engine'], model)
        with db.get_session() as s:
            s.add_all([model.Part(code='A1', title='Bolt'), model.Part(code='B2', title='Nut'),
                       model.Vault(title='gold')])
            s.add(model.User(name='Desk', username='desk', email='desk@example.org', is_active=True,
                             password=hash_password('pw'), roles=['bench.terminal']))
            s.commit()
        yield db
    finally:
        os.chdir(cwd)


SECRET = 'a-secret-for-the-gateways-long-enough'


@pytest.fixture(params=['flask', 'fastapi'])
def ask(app, request):
    """ask(method, path, query=, form=, json=, token=, files=, headers=, body=) -> (status, body)"""
    if request.param == 'flask':
        from flask import Flask
        host = Flask(__name__)
        srv.register_flask(host, app, app.plugins, SECRET)
        client = host.test_client()
    else:
        pytest.importorskip('httpx')            # what the test client of FastAPI is made of
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        host = FastAPI()
        srv.register_fastapi(host, app, app.plugins, SECRET)
        client = TestClient(host)

    def send(method, path, query=None, form=None, json=None, token=None, files=None,
             headers=None, body=None):
        headers = {**(headers or {}), **({'Authorization': f'Bearer {token}'} if token else {})}
        if files:           # name -> a field, or (bytes, filename)
            fields = {k: v for k, v in files.items() if isinstance(v, str)}
            sent = {k: v for k, v in files.items() if not isinstance(v, str)}
            r = client.post(path, data={**fields, **{k: (io.BytesIO(b), n) for k, (b, n) in sent.items()}},
                            headers=headers) \
                if request.param == 'flask' else \
                client.post(path, data=fields, files={k: (n, b) for k, (b, n) in sent.items()},
                            headers=headers)
            return r.status_code, (r.get_json() if request.param == 'flask' else r.json())
        r = client.open(path, method=method, query_string=query, json=json, headers=headers,
                        data=form if body is None else body) \
            if request.param == 'flask' else \
            client.request(method, path, params=query, data=form, json=json, content=body,
                           headers=headers)
        if not r.headers['content-type'].startswith('application/json'):
            return r.status_code, (r.data if request.param == 'flask' else r.content)
        return r.status_code, (r.get_json() if request.param == 'flask' else r.json())
    return send
