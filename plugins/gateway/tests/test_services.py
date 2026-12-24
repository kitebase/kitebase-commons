"""
The requests to a service, against one that runs beside the tests.

What has to hold: a request is an operation with its permission; what the
caller gives stays a value, in its segment of the path or in its field; the key
travels to the service and appears neither in an answer nor in the log; every
way a service fails is a refusal a person can read, and tells nothing of the
inside; only a GET is tried again; nothing goes to an address nobody declared.

    (cd server && uv run pytest -q ../commons/plugins/gateway/tests)
"""
import copy
import logging

import pytest
import yaml

from conftest import KEY

DESK = {'id': 1, 'username': 'desk', 'is_active': True, 'roles': ['bench.terminal']}


@pytest.fixture(autouse=True)
def keys(tmp_path, monkeypatch, vendor):
    (tmp_path / 'services.yaml').write_text(yaml.safe_dump({'supplier': KEY, 'open': KEY}), encoding='utf-8')
    monkeypatch.setenv('KITEBASE_SECRETS', str(tmp_path))
    vendor.handler.asked.clear()
    vendor.handler.failing = 0
    return tmp_path


@pytest.fixture
def call(app, monkeypatch):
    import gateway.services as services
    monkeypatch.setattr(services, 'RETRY_AFTER', 0)
    return lambda operation, /, **values: app.call(operation, values, context=DESK)


def test_a_record_with_the_names_of_the_declaration(call, vendor):
    reply = call('supplier_part', code='A1')
    assert (reply['status'], reply['data']) == ('success', {'code': 'A1', 'price': 1.5, 'none': None})
    asked = vendor.handler.asked[0]
    assert asked['path'] == '/v2/parts/A1'
    assert asked['headers']['Authorization'] == f'Bearer {KEY}'
    assert asked['headers']['User-Agent'] == 'bench/1.0'


def test_the_rows_of_an_answer(call, vendor):
    reply = call('supplier_stock', site='north & south')
    assert reply['data'] == [{'code': 'A1', 'qty': 3}, {'code': 'B2', 'qty': 0}]
    assert vendor.handler.asked[0]['query'] == {'site': 'north & south', 'open': 'true'}


def test_a_post_sends_json_and_its_answer_is_data(call, vendor):
    reply = call('supplier_order', code='A1', qty=2)
    assert (reply['status'], reply['code'], reply['data']) == ('success', 200, {'status': 'accepted', 'id': 7})
    assert vendor.handler.asked[0]['body'] == {'lines': [{'part': 'A1', 'qty': 2}], 'kind': 'web'}


def test_a_key_in_the_query(call, vendor):
    assert call('open_echo')['data'] == {'ok': True}
    assert vendor.handler.asked[0]['query'] == {'apikey': KEY}


def test_the_permission_is_the_one_of_the_request(call, vendor):
    assert call('supplier_secret')['code'] == 403
    assert vendor.handler.asked == []


@pytest.mark.parametrize('code', ['a/../b', 'x?y=1#z', '%2e%2e', 'a b'])
def test_a_value_stays_in_its_segment(call, vendor, code):
    assert call('supplier_part', code=code)['data']['code'] == code
    assert vendor.handler.asked[0]['path'].count('/') == 3 and vendor.handler.asked[0]['query'] == {}


@pytest.mark.parametrize('values', [{}, {'code': ''}, {'code': '..'}, {'code': '.'}, {'code': {'a': 1}}])
def test_a_wrong_value_never_leaves(call, vendor, values):
    assert call('supplier_part', **values)['code'] == 400
    assert vendor.handler.asked == []


def test_a_caller_may_send_any_name(call):
    assert call('supplier_part', code='A1', operation='x', name='y')['status'] == 'success'


@pytest.mark.parametrize('kind, code, words', [
    ('404', 404, 'has nothing'), ('429', 503, 'too many'), ('401', 502, 'does not accept the key'),
    ('400', 502, '(400)'), ('500', 502, '(500)'), ('503', 503, 'not reachable'),
    ('slow', 504, '0.5 seconds'), ('page', 502, 'not JSON'), ('away', 502, 'sends to')])
def test_a_failure_is_a_refusal_to_read(call, kind, code, words):
    reply = call('supplier_answer', kind=kind)
    assert (reply['status'], reply['code']) == ('error', code)
    assert words in reply['message'] and reply['message'].startswith('The supplier')
    assert 'inside' not in str(reply) and 'traceback' not in reply


def test_nobody_there(call, app, monkeypatch):
    monkeypatch.setitem(app.plugins.data['services']['supplier'], 'url', 'http://localhost:9')
    assert call('supplier_part', code='A1')['code'] == 503


def test_an_answer_too_large(call, monkeypatch):
    import gateway.services as services
    monkeypatch.setattr(services, 'MAX_ANSWER', 10)
    assert 'too much' in call('supplier_part', code='A1')['message']


def test_rows_that_are_not_there(call, app, monkeypatch):
    monkeypatch.setitem(app.plugins.data['services']['supplier']['requests']['supplier_stock'], 'rows', 'other')
    assert call('supplier_stock', site='x')['code'] == 502


def test_an_empty_answer_is_nothing(call):
    assert call('supplier_answer', kind='empty')['data'] is None


def test_a_redirect_is_followed_at_home_only(call, vendor):
    assert call('supplier_answer', kind='moved')['data']['partNumber'] == 'A1'
    vendor.handler.asked.clear()
    call('supplier_answer', kind='away')
    assert [a['path'] for a in vendor.handler.asked] == ['/v2/answer/away']


def test_a_get_is_tried_once_more(call, vendor):
    vendor.handler.failing = 1
    assert call('supplier_answer', kind='tired')['data'] == {'ok': True}
    vendor.handler.asked.clear()
    vendor.handler.failing = 9
    assert call('supplier_answer', kind='tired')['code'] == 503
    assert len(vendor.handler.asked) == 2


def test_a_post_is_sent_once(call, app, vendor, monkeypatch):
    order = app.plugins.data['services']['supplier']['requests']['supplier_order']
    monkeypatch.setitem(order, 'path', '/answer/503')
    assert call('supplier_order', code='A1', qty=1)['code'] == 503
    assert len(vendor.handler.asked) == 1


@pytest.mark.parametrize('content', [None, 'other: x', 'supplier: "a\\nb"', 'supplier: {a: 1}'])
def test_without_a_good_key_nothing_leaves(call, keys, vendor, content):
    (keys / 'services.yaml').unlink()
    if content:
        (keys / 'services.yaml').write_text(content, encoding='utf-8')
    reply = call('supplier_part', code='A1')
    assert reply['code'] == 503 and 'key' in reply['message']
    assert vendor.handler.asked == []


def test_the_log_has_neither_the_key_nor_the_values(call, caplog):
    with caplog.at_level(logging.DEBUG, logger='kitebase'):
        call('supplier_part', code='PRIVATE')
        call('open_echo')
        call('supplier_answer', kind='500')
    assert "service 'supplier' supplier_part -> 200" in caplog.text
    assert KEY not in caplog.text and 'PRIVATE' not in caplog.text


def test_code_of_the_server_asks_without_the_envelope(app, keys):
    from gateway.services import ask
    from kitebase.errors import NotFound
    assert ask('supplier_part', code='A1')['price'] == 1.5
    with pytest.raises(NotFound):
        ask('supplier_answer', kind='404')


def test_check_is_silent_on_a_good_declaration(app):
    from gateway.services import check
    assert check(app) == []


@pytest.mark.parametrize('change, words', [
    (lambda s: s.update(url='ftp://x'), 'the address'), (lambda s: s.update(url='https://x/a?b=1'), 'the address'),
    (lambda s: s.update(url='http://api.example.com'), 'readable'), (lambda s: s.update(ke=1), "'ke'"),
    (lambda s: s.update(key='abc'), 'where the key goes'),
    (lambda s: s['requests']['supplier_part'].pop('access'), 'access:'),
    (lambda s: s['requests']['supplier_part'].update(path='parts'), 'starts with /'),
    (lambda s: s['requests']['supplier_part'].update(method='PUT'), 'GET or a POST'),
    (lambda s: s['requests']['supplier_part'].update(body={}), 'method: POST'),
    (lambda s: s['requests'].update(supplier_part='x'), 'is a map')])
def test_check_names_a_mistake(app, monkeypatch, change, words):
    from gateway.services import check
    data = copy.deepcopy(app.plugins.data['services'])
    change(data['supplier'])
    monkeypatch.setitem(app.plugins.data, 'services', data)
    assert any(words in issue['message'] for issue in check(app)), check(app)


def test_check_says_a_key_is_missing(app, keys):
    from gateway.services import check
    (keys / 'services.yaml').write_text('open: x', encoding='utf-8')
    assert [i['path'] for i in check(app)] == ['services.supplier.key']


def test_two_services_cannot_declare_one_request(app, monkeypatch):
    from gateway.services import register
    data = copy.deepcopy(app.plugins.data['services'])
    data['open']['requests']['supplier_part'] = {'access': 'bench.use', 'path': '/x'}
    monkeypatch.setitem(app.plugins.data, 'services', data)
    with pytest.raises(ValueError, match='supplier_part'):
        register(app)


def test_an_operation_says_what_it_takes_and_answers(app):
    said = app.dispatcher.endpoints
    assert said['supplier_part'].__doc__ == \
        'GET /parts/{code} of The supplier.\n\nTakes: code. Answers code, none, price.'
    assert 'Takes: note?, site. Answers rows: code, qty.' in said['supplier_stock'].__doc__
    assert 'Takes: code, qty.' in said['supplier_order'].__doc__
