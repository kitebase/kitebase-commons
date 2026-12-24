"""
The programs that call without logging in: with a key, or signing the body.

What has to hold, under Flask and FastAPI: the caller is the user whose secret
it shows, with the permissions of that user; the secret of one gateway opens no
other; a signature is of these bytes, of this moment, and of nothing in the
URL; a secret that changes has a time when both hold; `check` names what is
missing, and a refusal says nothing of what was expected.

    (cd server && uv run pytest -q ../commons/plugins/gateway/tests)
"""
import base64
import copy
import hashlib
import hmac
import json
import time

import pytest

from conftest import CALLERS, GATEWAYS

NEW, OLD = CALLERS['shop']['desk']
A1 = {'param1': 'A1'}
BOLT = (200, {'success': True, 'value': 'Bolt'})
JSON = {'Content-Type': 'application/json'}


# ── The key ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('key', [NEW, OLD])
def test_a_key_opens_as_its_user_the_old_one_beside_the_new(ask, key):
    assert ask('GET', '/api/shop/part', query=A1, headers={'X-Api-Key': key}) == BOLT


def test_a_key_may_come_as_a_bearer(ask):
    key = CALLERS['bearer']['desk']
    assert ask('GET', '/api/bearer/part', query=A1, token=key) == BOLT
    assert ask('GET', '/api/bearer/part', query=A1, headers={'Authorization': key})[0] == 401
    assert ask('GET', '/api/bearer/part', query=A1, headers={'Authorization': f'Basic {key}'})[0] == 401


@pytest.mark.parametrize('headers', [
    {}, {'X-Api-Key': ''}, {'X-Api-Key': 'the-new-key'}, {'X-Api-Key': CALLERS['bearer']['desk']},
    {'X-Api-Key': 'desk'}, {'Authorization': f'Bearer {NEW}'}])
def test_anything_else_is_nobody(ask, headers):
    status, body = ask('GET', '/api/shop/part', query=A1, headers=headers)
    assert status == 401 and body == {'success': False, 'error': True,
                                      'message': 'The key is missing or not valid'}


def test_a_key_in_the_url_is_not_read(ask):
    assert ask('GET', '/api/shop/part', query={**A1, 'X-Api-Key': NEW, 'key': NEW})[0] == 401


def test_the_user_of_a_key_has_its_permissions_and_must_exist(ask):
    assert ask('GET', '/api/shop/vault', query={'param1': 'gold'}, headers={'X-Api-Key': NEW})[0] == 403
    gone = CALLERS['shop']['nobody']
    assert ask('GET', '/api/shop/part', query=A1, headers={'X-Api-Key': gone})[0] == 401


def test_a_key_opens_neither_the_api_nor_another_gateway(ask):
    asked = {'format': 'records', 'query': {'table': 'Part', 'select': ['title']}}
    assert ask('POST', '/kitebase/endpoint/query', json=asked, token=NEW)[0] == 401
    assert ask('GET', '/api/v1/part', query=A1, token=NEW)[0] == 401


# ── The signature ────────────────────────────────────────────────────────────

ORDER = {'order': {'lines': [{'qty': 3}, {'qty': 9}], 'note': ' twice'}}


def stamped(body, at=None, secret=CALLERS['hooks']['desk'], **extra):
    stamp = str(int(time.time() if at is None else at))
    mac = hmac.new(secret.encode(), f'{stamp}.'.encode() + body, hashlib.sha256).hexdigest()
    return {**JSON, 'X-Timestamp': stamp, 'X-Signature': f'sha256={mac}', **extra}


def test_a_signed_body_brings_what_is_inside_it(ask):
    body = json.dumps(ORDER).encode()
    assert ask('POST', '/hooks/stamped/paid', body=body, headers=stamped(body)) == \
        (200, {'success': True, 'value': 5, 'message': 'for desk twice'})


def test_a_signature_of_the_body_alone_in_base64(ask):
    body = json.dumps(ORDER).encode()
    mac = base64.b64encode(hmac.new(b'the-plain-secret', body, hashlib.sha256).digest()).decode()
    assert ask('POST', '/hooks/plain/paid', body=body, headers={**JSON, 'X-Mac': mac})[0] == 200
    assert ask('POST', '/hooks/plain/paid', body=body + b' ', headers={**JSON, 'X-Mac': mac})[0] == 401


def test_a_signature_is_of_these_bytes_and_of_this_moment(ask):
    body = json.dumps(ORDER).encode()
    good = stamped(body)
    now = time.time()
    for sent, headers in [
            (body.replace(b'3', b'4'), good),                       # changed on the way
            (body, JSON),                                           # not signed
            (body, {**good, 'X-Signature': good['X-Signature'][7:]}),
            (body, {**good, 'X-Signature': 'sha256='}),
            (body, stamped(body, secret='another')),
            (body, stamped(body, at=now - 3600)),                   # sent again later
            (body, stamped(body, at=now + 3600)),
            (body, {**good, 'X-Timestamp': str(int(now) + 1)}),     # made younger
            (body, {**good, 'X-Timestamp': 'now'}),
            (b'', stamped(b''))]:                                   # nothing to vouch for
        status, answer = ask('POST', '/hooks/stamped/paid', body=sent, headers=headers)
        assert (status, answer['message']) == (401, 'The signature is missing or not valid')


def test_what_is_not_signed_is_not_read(ask):
    """The URL can be changed on the way: a parameter there is not received."""
    body = b'{"order": {"lines": []}}'
    status, answer = ask('POST', '/hooks/stamped/paid', query={'order.lines.0.qty': '9'},
                         body=body, headers=stamped(body))
    assert status == 400 and 'order.lines.0.qty' in answer['message']


def test_a_multipart_is_never_signed(ask):
    status, _answer = ask('POST', '/hooks/stamped/paid', files={'order': 'x', 'f': (b'1', 'a')},
                          headers={k: v for k, v in stamped(b'').items() if k != 'Content-Type'})
    assert status == 401


# ── The values of a nested body ──────────────────────────────────────────────

@pytest.mark.parametrize('sent', [
    {}, {'order': 'x'}, {'order': None}, {'order': {'lines': [[]]}}, {'order': {'lines': {'0': 1}}},
    {'order': {'lines': [{'qty': {'op': 'ne'}}]}}, {'order': {'lines': [{'qty': [1]}]}}])
def test_a_path_that_leads_nowhere_is_a_missing_value(ask, sent):
    body = json.dumps(sent).encode()
    assert ask('POST', '/hooks/stamped/paid', body=body, headers=stamped(body))[0] == 400


# ── kitebase check ───────────────────────────────────────────────────────────

@pytest.mark.parametrize('name, change, path, said', [
    ('shop', {'key': {'query': 'key'}}, 'key', 'where the key is'),
    ('hooks', {'signature': None}, 'signature', 'where the signature is'),
    ('hooks', {'signature': {'header': 'X', 'encoding': 'b32'}}, 'signature.encoding', 'hex, base64'),
    ('hooks', {'signature': {'header': 'X', 'heder': 'Y'}}, 'signature.heder', 'not a key'),
    ('hooks', {'signature': {'header': 'X', 'tolerance': 'long'}}, 'signature.tolerance', 'seconds'),
])
def test_check_names_the_mistake_of_an_identity(app, monkeypatch, name, change, path, said):
    from gateway.gateways import check
    gateways = copy.deepcopy(GATEWAYS['gateways'])
    gateways[name].update(change)
    monkeypatch.setitem(app.plugins.data, 'gateways', gateways)
    assert [(i['path'], said in i['message']) for i in check(app)] == [(f'gateways.{name}.{path}', True)]


def test_check_wants_a_post_for_a_signature(app, monkeypatch):
    from gateway.gateways import check
    gateways = copy.deepcopy(GATEWAYS['gateways'])
    gateways['hooks']['routes']['paid']['method'] = 'GET'
    monkeypatch.setitem(app.plugins.data, 'gateways', gateways)
    assert [i['path'] for i in check(app)] == ['gateways.hooks.routes.paid.method']


def test_without_its_secrets_a_gateway_opens_to_nobody(app, ask, monkeypatch, tmp_path):
    from gateway.gateways import check
    monkeypatch.setenv('KITEBASE_SECRETS', str(tmp_path))
    status, answer = ask('GET', '/api/shop/part', query=A1, headers={'X-Api-Key': NEW})
    assert status == 500 and str(tmp_path) not in answer['message']
    assert {(i['path'], i['severity']) for i in check(app)} == {
        (f'gateways.{name}.identity', 'warning') for name in CALLERS}
