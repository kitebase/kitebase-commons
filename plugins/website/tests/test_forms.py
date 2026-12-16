"""
The forms of a site: the door open to anyone, and what passes it.

What has to hold: a page of another site is refused unless it is listed, and so
is a POST that says no origin; a filled trap is thanked and sends nothing; only
the declared fields arrive, in their types, a line break never in a field of one
line; a computation is asked, for that form, and is good once, yet is not lost
to a mistake in a field or to a delivery that failed; the refusal of an endpoint
is told in its words, any other failure is not; the message keeps what a
stranger wrote as a parameter, never in the text of the body; a declaration with
a mistake says where; an exported page sends to the server it is told.

    (cd commons/demo && uv run pytest -q ../plugins/website/tests)
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN.parent))

import kitebase.web                                                      # noqa: E402
from kitebase.web import WebRequest                                      # noqa: E402

from website import forms                                                # noqa: E402
from website.engine import PageNotFound, Site, SiteError, load_widgets   # noqa: E402

WIDGETS = load_widgets([('website', PLUGIN / 'widgets')])
HERE, LISTED = 'http://example.org', 'http://static.example.com'
CONTACT = {
    'fields': [{'name': 'name', 'label': 'Your name', 'required': True, 'max': 20},
               {'row': [{'name': 'zip', 'width': 1}, {'name': 'city', 'width': 3}]},
               {'name': 'email', 'type': 'email', 'required': True},
               {'name': 'seats', 'type': 'number'}, {'name': 'day', 'type': 'date'},
               {'name': 'about', 'type': 'select', 'options': {'r': 'Rooms', 'l': 'Loans'}},
               {'name': 'message', 'type': 'textarea'},
               {'name': 'privacy', 'type': 'checkbox', 'required': True}],
    'done': 'Thank you!', 'messages': {'required': 'Serve.'}, 'endpoint': 'contact_request'}
GOOD = {'name': 'Ann', 'email': 'ann@example.net', 'privacy': 'x'}


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """The form `contact`; `send(fields)` posts them with a proof, `got` is what arrived."""
    (tmp_path / 'forms').mkdir()
    kitebase.web.set_secret('a-secret-for-the-forms-long-enough')
    forms._USED.clear()
    d = SimpleNamespace(root=tmp_path, got=[], reply={'status': 'success', 'data': None})

    def call(endpoint, params):
        d.got.append((endpoint, params))
        return d.reply

    monkeypatch.setattr(forms.kitebase.utils, 'get_app', lambda: SimpleNamespace(call=call))

    def declare(data, name='contact'):
        (tmp_path / 'forms' / f'{name}.yaml').write_text(yaml.safe_dump(data), encoding='utf-8')

    def ask(method='POST', fields=None, origin=HERE, name='contact'):
        headers = {'host': 'example.org', **({'origin': origin} if origin else {})}
        reply = forms.answer(tmp_path, name, WebRequest('', method=method, form=fields or {}, headers=headers), [LISTED])
        return reply.status, json.loads(reply.body), reply.headers

    def prove(name='contact'):
        c = ask('GET', name=name)[1]
        return {'token': c['token'], 'number': str(next(
            n for n in range(c['range']) if forms._hash(c['salt'], n) == c['hash']))}

    d.declare, d.ask, d.prove = declare, ask, prove
    d.send = lambda fields, **more: ask(fields={**prove(), **fields}, **more)
    declare(CONTACT)
    return d


@pytest.mark.parametrize('origin, status', [(HERE, 200), (LISTED, 200), ('http://evil.example', 403), ('null', 403)])
def test_only_the_sites_listed_reach_the_form(desk, origin, status):
    asked, _, headers = desk.ask('GET', origin=origin)
    assert asked == status and desk.send(GOOD, origin=origin)[0] == status
    assert headers.get('Access-Control-Allow-Origin') == (LISTED if origin == LISTED else None)
    assert len(desk.got) == (status == 200)


def test_a_post_that_does_not_say_where_it_comes_from_is_refused(desk):
    assert desk.send(GOOD, origin=None)[0] == 403 and desk.got == []


def test_the_trap_is_thanked_and_sends_nothing(desk):
    assert desk.send({**GOOD, 'homepage': 'x'})[1] == {'status': 'done', 'message': 'Thank you!'}
    assert desk.got == []


def test_the_declared_fields_arrive_in_their_types_and_no_other(desk):
    status, _, _ = desk.send({**GOOD, 'name': ' Ann\r\nBcc: x ', 'seats': '3', 'day': '2026-12-15', 'about': 'r',
                              'message': 'one\r\n\r\ntwo\x00', 'is_admin': '1'})
    assert status == 200
    assert desk.got == [('contact_request', {
        'name': 'Ann Bcc: x', 'zip': None, 'city': None, 'email': 'ann@example.net', 'seats': 3,
        'day': '2026-12-15', 'about': 'r', 'message': 'one\n\ntwo', 'privacy': True})]


def test_the_params_of_the_form_go_with_the_fields_whatever_is_sent(desk):
    desk.declare({**CONTACT, 'params': {'campaign': 'Website'}})
    assert desk.send({**GOOD, 'campaign': 'Mine'})[0] == 200
    assert desk.got[0][1]['campaign'] == 'Website'


def test_what_is_wrong_is_said_by_field(desk):
    status, data, _ = desk.send({'name': 'x' * 21, 'email': 'a@b, c@example.org', 'seats': 'many', 'day': '2026-13-01',
                                 'about': 'z'})
    assert status == 422 and data['fields'].keys() == {'name', 'email', 'seats', 'day', 'about', 'privacy'}
    assert '20' in data['fields']['name'] and data['fields']['privacy'] == 'Serve.'
    assert desk.got == []


def test_a_proof_is_asked_and_is_good_once(desk):
    assert desk.ask(fields=GOOD)[0] == 409
    proof = desk.prove()
    assert desk.ask(fields={**GOOD, **proof, 'number': '-1'})[0] == 409
    assert desk.ask(fields={'email': 'no', **proof})[0] == 422           # a mistake does not spend it
    assert desk.ask(fields={**GOOD, **proof})[0] == 200
    assert desk.ask(fields={**GOOD, **proof})[0] == 409
    assert len(desk.got) == 1


def test_a_proof_is_of_one_form_and_grows_old(desk, monkeypatch):
    desk.declare(CONTACT, 'other')
    assert desk.ask(fields={**GOOD, **desk.prove('other')})[0] == 409
    proof = desk.prove()
    monkeypatch.setattr(forms, 'PROOF_AGE', -1)
    assert desk.ask(fields={**GOOD, **proof})[0] == 409


def test_a_refusal_is_told_and_a_failure_is_not(desk):
    proof = desk.prove()
    desk.reply = {'status': 'error', 'code': 400, 'message': 'We are closed in August.'}
    assert desk.ask(fields={**GOOD, **proof})[1]['message'] == 'We are closed in August.'
    desk.reply = {'status': 'error', 'code': 500, 'message': 'column x of table y'}
    assert desk.ask(fields={**GOOD, **proof})[1]['message'] == forms.MESSAGES['failed']
    desk.reply = {'status': 'success'}                                   # the proof was given back
    assert desk.ask(fields={**GOOD, **proof})[0] == 200


def test_what_a_stranger_wrote_stays_a_parameter_of_the_message(desk, monkeypatch):
    mails = []
    monkeypatch.setitem(sys.modules, 'smtp', SimpleNamespace())
    monkeypatch.setitem(sys.modules, 'smtp.mailer', SimpleNamespace(send=mails.append))
    data = {k: v for k, v in CONTACT.items() if k != 'endpoint'}
    desk.declare({**data, 'mail': {'account': 'office', 'to': 'info@example.org', 'reply_to': 'email',
                                   'subject': 'From {name}, {city}'}})
    assert desk.send({**GOOD, 'about': 'r', 'message': '[[$email]] **a**\n[b](http://c)'})[0] == 200
    [mail] = mails
    assert (mail['to'], mail['reply_to'], mail['subject']) == ('info@example.org', 'ann@example.net', 'From [[$name]], ')
    assert '**a**' not in mail['body'] and '[[$message]]' in mail['body'] and '[[$city]]' not in mail['body']
    assert mail['params']['about'] == 'Rooms' and mail['params']['message'].startswith('[[$email]]')


@pytest.mark.parametrize('change, said', [
    ({'fields': []}, 'fields'), ({'endpoint': None}, 'goes nowhere'), ({'colour': 1}, 'colour'),
    ({'fields': [{'name': 'a', 'type': 'file'}]}, "type 'file'"), ({'fields': [{'name': 'homepage'}]}, 'homepage'),
    ({'fields': [{'name': 'a'}, {'row': [{'name': 'a'}]}]}, 'two fields'),
    ({'fields': [{'name': 'a', 'type': 'select'}]}, 'options'), ({'fields': [{'name': 'a', 'max': 0}]}, 'max'),
    ({'params': {'name': 'x'}}, 'already'), ({'params': 'x'}, 'mapping'),
    ({'mail': {'to': 'a@b.c'}}, 'account'), ({'messages': {'wow': 'x'}}, 'messages'),
    ({'mail': {'account': 'o', 'to': 'a@b.c', 'subject': '{who}'}}, '{who}'),
    ({'mail': {'account': 'o', 'to': 'a@b.c', 'subject': 's', 'reply_to': 'name'}}, 'reply_to'),
])
def test_a_mistake_in_the_declaration_says_where(desk, change, said):
    desk.declare({**CONTACT, **change})
    with pytest.raises(SiteError, match=r'forms/contact\.yaml') as e:
        forms.load_form(desk.root, 'contact')
    assert said in str(e.value)


@pytest.mark.parametrize('name', ['nothing', '../site', ''])
def test_a_form_that_is_not_there_is_not_found(desk, name):
    with pytest.raises(PageNotFound):
        desk.ask('GET', name=name)


def test_the_page_draws_the_form_and_says_where_it_goes(desk):
    (desk.root / 'pages').mkdir()
    (desk.root / 'pages/index.yaml').write_text(yaml.safe_dump(
        {'content': [{'type': 'form', 'form': 'contact'}]}), encoding='utf-8')

    def drawn(**more):
        return Site(desk.root, WIDGETS, [PLUGIN / 'templates'], '/site', **more).render('')

    html = drawn()
    assert 'action="/site/_form/contact"' in html and '--width: 3;' in html and '_widgets/form.js' in html
    assert 'action="https://app.example.org/site/_form/contact"' in \
        drawn(static=True, forms_at='https://app.example.org/site')
    # An export that has nowhere to send it shows the words for who has no script.
    nowhere = drawn(static=True, forms_at='')
    assert '<form' not in nowhere and 'needs JavaScript' in nowhere
