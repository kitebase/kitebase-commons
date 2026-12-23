"""
A gateway in an application with access control on, under Flask and FastAPI.

What has to hold: a command answers the field of the row in its envelope; the
token comes in the form or as a Bearer, and opens its own gateway only, never
the dispatcher nor another one; the token of a login opens none; the operation
runs as the user, so what a role does not grant is refused; an account
switched off stops at the next request; what the caller sends is a value,
never a piece of the query; a failure tells nothing of itself; a mistake in
the declaration is named by `check`.

    (cd server && uv run pytest -q ../commons/plugins/gateway/tests)
"""
import copy
import importlib.util
import io
import os
import sys
from pathlib import Path

import pytest
import yaml

import kitebase.plugins
import kitebase.server_utils as srv
import kitebase.source
import kitebase.utils
from kitebase.transforms import hash_password

COMMONS = Path(__file__).resolve().parents[2]
SECRET = 'a-secret-for-the-gateways-long-enough'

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
    return {'status': 'success', 'data': int(data['a']) + data['b'], 'message': f'for {who}'}


@endpoint('bench_broken', access='bench.use')
def bench_broken(data):
    raise RuntimeError('the inside of the server')
'''


@pytest.fixture(scope='module')
def app(tmp_path_factory):
    root = tmp_path_factory.mktemp('gateway')
    bench = root / 'plugins' / 'bench'
    bench.mkdir(parents=True)
    for name, content in {'config': {'name': 'bench', 'depends_on': ['gateway', 'acl', 'users']},
                          'model': BENCH_MODEL, 'acl': BENCH_ACL, 'gateways': GATEWAYS}.items():
        (bench / f'{name}.yaml').write_text(yaml.safe_dump(content), encoding='utf-8')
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


@pytest.fixture(params=['flask', 'fastapi'])
def ask(app, request):
    """ask(method, path, query=, form=, json=, token=, files=) -> (status, body)"""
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

    def send(method, path, query=None, form=None, json=None, token=None, files=None):
        if files:           # name -> a field, or (bytes, filename)
            fields = {k: v for k, v in files.items() if isinstance(v, str)}
            sent = {k: v for k, v in files.items() if not isinstance(v, str)}
            r = client.post(path, data={**fields, **{k: (io.BytesIO(b), n) for k, (b, n) in sent.items()}}) \
                if request.param == 'flask' else \
                client.post(path, data=fields, files={k: (n, b) for k, (b, n) in sent.items()})
            return r.status_code, (r.get_json() if request.param == 'flask' else r.json())
        r = client.open(path, method=method, query_string=query, data=form, json=json,
                        headers={'Authorization': f'Bearer {token}'} if token else {}) \
            if request.param == 'flask' else \
            client.request(method, path, params=query, data=form, json=json,
                           headers={'Authorization': f'Bearer {token}'} if token else {})
        if not r.headers['content-type'].startswith('application/json'):
            return r.status_code, (r.data if request.param == 'flask' else r.content)
        return r.status_code, (r.get_json() if request.param == 'flask' else r.json())
    return send


@pytest.fixture
def token(ask):
    status, body = ask('POST', '/api/v1/token', form={'user': 'desk', 'password': 'pw', 'folder': 'x'})
    assert status == 200 and body['success'] is True
    return body['token']


def test_a_command_answers_a_field_of_the_row(ask, token):
    assert ask('GET', '/api/v1/part', query={'param1': 'A1'}, token=token) == \
        (200, {'success': True, 'value': 'Bolt'})


def test_the_token_may_come_in_the_form(ask, token):
    status, body = ask('POST', '/api/v1/total', form={'token': token, 'a': '3'})
    assert (status, body) == (200, {'success': True, 'value': 5, 'message': 'for desk'})


def test_a_json_body_brings_the_parameters(ask, token):
    assert ask('POST', '/api/v1/total', json={'a': 4}, token=token)[1]['value'] == 6


def test_a_wrong_password_gives_no_token(ask):
    status, body = ask('POST', '/api/v1/token', form={'user': 'desk', 'password': 'no'})
    assert status == 401 and body['error'] is True and body['message'] and 'token' not in body


def test_the_token_opens_its_own_gateway_only(ask, token):
    assert ask('GET', '/api/others/part', query={'param1': 'A1'}, token=token)[0] == 401
    assert ask('POST', '/kitebase/endpoint/query', json=by('Part', 'code'), token=token)[0] == 401


def test_the_token_of_a_login_opens_no_gateway(ask):
    login = ask('POST', '/kitebase/auth/login', json={'username': 'desk', 'password': 'pw'})[1]
    assert ask('GET', '/api/v1/part', query={'param1': 'A1'}, token=login['data']['token'])[0] == 401


def test_without_a_token_only_the_public_route_answers(ask):
    assert ask('GET', '/api/v1/status') == (200, {'success': True, 'version': '1'})
    assert ask('GET', '/api/v1/part', query={'param1': 'A1'})[0] == 401


def test_the_operation_runs_with_the_permissions_of_the_user(ask, token):
    status, body = ask('GET', '/api/v1/vault', query={'param1': 'gold'}, token=token)
    assert status == 403 and body['success'] is False


def test_an_account_switched_off_stops_at_the_next_request(app, ask, token):
    def switch(on):
        with app.get_session() as s:
            s.query(app.models['User']).filter_by(username='desk').update({'is_active': on})
            s.commit()
    switch(False)
    try:
        assert ask('GET', '/api/v1/part', query={'param1': 'A1'}, token=token)[0] == 401
    finally:
        switch(True)


@pytest.mark.parametrize('sent', ['nothing', "A1' OR '1'='1", '$param1', '%', 'Part.code'])
def test_what_arrives_is_a_value(ask, token, sent):
    status, body = ask('GET', '/api/v1/part', query={'param1': sent}, token=token)
    assert status == 404 and body['success'] is False


def test_what_is_refused_says_why(ask, token):
    status, body = ask('GET', '/api/v1/part', token=token)
    assert status == 400 and 'param1' in body['message']
    assert ask('POST', '/api/v1/total', json={'a': {'op': 'ne'}}, token=token)[0] == 400
    assert ask('POST', '/api/v1/total', json=[1], token=token)[0] == 400
    assert ask('GET', '/api/v1/unknown', token=token)[0] == 404
    assert ask('GET', '/api/v1/total', token=token)[0] == 405


def test_a_file_arrives_and_what_is_optional_may_not(app, ask, token):
    sent = {'token': token, 'file': (b'12345', 'list 10:30.json')}
    assert ask('POST', '/api/v1/size', files=sent)[1] == \
        {'success': True, 'value': 5, 'message': 'list 10:30.json None'}
    assert ask('POST', '/api/v1/size', files={**sent, 'note': 'n'})[1]['message'].endswith(' n')
    assert ask('POST', '/api/v1/size', form={'token': token})[0] == 400


def test_a_file_leaves_as_it_is(ask, token):
    assert ask('GET', '/api/v1/sheet', query={'name': 'a.sheet'}, token=token) == \
        (200, b'\x00the sheet')


def test_a_route_may_answer_in_another_shape(ask, token):
    assert ask('GET', '/api/v1/sheet', query={'name': 'none'}, token=token)[0] == 404
    assert ask('GET', '/api/v1/plain', query={'name': 'none'}, token=token) == (200, {'said': 404})


def test_a_failure_does_not_tell_the_inside_of_the_server(ask, token):
    status, body = ask('GET', '/api/v1/broken', token=token)
    assert status == 500 and 'inside' not in str(body)


def test_a_gateway_without_a_prefix_is_not_open(app):
    from gateway.gateways import bases
    assert sorted(bases(app)) == ['/api/others', '/api/v1']


@pytest.fixture
def declare(app, monkeypatch):
    def put(gateways):
        monkeypatch.setitem(app.plugins.data, 'gateways', gateways)
    return put


def test_two_gateways_on_one_prefix_are_named(app, declare):
    from gateway.gateways import bases
    declare({'a': {'prefix': '/x'}, 'b': {'prefix': '/x'}})
    with pytest.raises(ValueError, match="'a' and 'b'"):
        bases(app)


def test_the_bench_passes_check(app):
    from kitebase.diagnostics import run_checks
    assert [i for i in run_checks(app) if i['path'].startswith('gateways')] == []


def test_check_names_a_key_nobody_reads(app, declare):
    from gateway.gateways import check
    declare({'g': {'prefx': '/x'}})
    assert [i['path'] for i in check(app)] == ['gateways.g.prefx']


@pytest.mark.parametrize('change, said', [
    ({'operation': 'nope'}, 'no operation'),
    ({'identity': 'none'}, 'runs as somebody'),
    ({'identity': 'who'}, 'no identity'),
    ({'method': 'PUT'}, 'GET or to POST'),
    ({'value': None}, 'value: is missing'),
    ({'reply': 'who'}, 'no reply'),
    ({'operations': 'query'}, 'not a key'),
    ({'answer': {}}, 'takes the place'),
])
def test_check_names_the_mistake(app, declare, change, said):
    from gateway.gateways import check
    gateways = copy.deepcopy(GATEWAYS['gateways'])
    gateways['terminals']['routes']['part'].update(change)
    declare(gateways)
    assert [said in i['message'] for i in check(app)] == [True]


def test_a_route_with_the_name_of_the_token_is_refused(app, declare):
    from gateway.gateways import check
    declare({'g': {'routes': {'token': {'identity': 'none', 'answer': {}}}}})
    assert ['answered by the identity' in i['message'] for i in check(app)] == [True]
