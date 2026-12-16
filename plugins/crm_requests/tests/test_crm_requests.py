"""
A request from outside, until a person decides on it.

What has to hold: what a stranger sends writes a request and its campaign, and no
partner nor opportunity; the partner who has the email is proposed, a contact as
its company, and never taken without asking; the opportunity keeps the campaign
and the words; what is decided is archived, and comes back as new; an opportunity
is not undone from here; only the old ones already decided on are deleted, after
saying how many, and their opportunities stay; sending gives no right to read.

    (cd commons/demo && uv run pytest -q ../plugins/crm_requests/tests)
"""
from datetime import timedelta

import pytest

import kitebase.context
from kitebase import access, apptime
from kitebase.endpoints import CommandDispatcher

LAURA = {'name': 'Laura Bell', 'email': 'laura@example.net', 'message': 'Forty copies.', 'city': 'York'}


def call(operation, **parameters):
    return CommandDispatcher().send({'operation': operation, 'parameters': parameters})


def count(app, model):
    with app.get_session() as s:
        return s.query(app.models[model]).count()


def rows(app, model='CrmRequest'):
    with app.get_session() as s:
        found = s.query(app.models[model]).order_by(app.models[model].id).all()
        s.expunge_all()
        return found


@pytest.fixture
def ready(app):
    """A pipeline with one stage, and a request from Laura."""
    from crm.api import make_pipeline
    with app.get_session() as s:
        make_pipeline(s, 'Sales', ['New'])
        s.commit()
    assert call('crm_request_send', **LAURA, about='Binding', campaign='Website')['status'] == 'success'
    return rows(app)[0].id


def test_what_is_sent_waits_and_touches_nothing_else(app, ready):
    partners = count(app, 'Partner')
    call('crm_request_send', **LAURA, campaign='Website')
    assert [r.state for r in rows(app)] == ['new', 'new']
    assert [c.name for c in rows(app, 'Campaign')] == ['Website']
    assert count(app, 'Partner') == partners and count(app, 'Opportunity') == 0


@pytest.mark.parametrize('change', [{'name': ' '}, {'message': None}, {'city': 'x' * 81}])
def test_what_cannot_be_kept_is_refused(app, change):
    assert call('crm_request_send', **{**LAURA, **change})['status'] == 'error'
    assert rows(app) == []


def test_the_partner_is_proposed_and_chosen_by_a_person(app, ready):
    Partner = app.models['Partner']
    with app.get_session() as s:
        s.add(Partner(kind='person', name='Bell, L.', email='Laura@Example.net', parent_id=2))
        s.commit()
    data = call('crm_request_accept', id=ready)['data']
    assert data['action'] == 'choose' and count(app, 'Opportunity') == 0
    assert [o['then']['params']['partner'] for o in data['options']] == [2, 'new']
    assert 'Hillside' in data['options'][0]['label'] and 'Bell, L.' in data['options'][0]['label']


def test_an_accepted_request_is_an_opportunity_with_its_campaign(app, ready):
    data = call('crm_request_accept', id=ready, partner='new')['data']
    [opportunity], [request] = rows(app, 'Opportunity'), rows(app)
    assert (data['action'], data['id']) == ('open_form', opportunity.id)
    assert opportunity.name == 'Binding: Laura Bell' and 'Forty copies.' in opportunity.description
    assert opportunity.campaign_id == request.campaign_id is not None
    assert rows(app, 'Partner')[-1].email == 'laura@example.net'
    assert (request.state, request.opportunity_id, request.active) == ('accepted', opportunity.id, False)
    assert call('crm_request_accept', id=ready, partner=1)['status'] == 'error'
    # Closed in the CRM, not from here
    assert call('crm_request_decide', id=ready, state='new')['data']['touched'] == []


def test_a_decision_archives_and_is_taken_back(app, ready):
    call('crm_request_decide', ids=[ready], state='unwanted')
    [request] = rows(app)
    assert (request.state, request.active) == ('unwanted', False) and request.handled_at
    call('crm_request_decide', id=ready, state='new')
    [request] = rows(app)
    assert (request.state, request.active, request.handled_at) == ('new', True, None)
    assert call('crm_request_decide', id=ready, state='accepted')['status'] == 'error'


def test_the_old_ones_are_counted_then_deleted(app, ready):
    for _ in range(3):
        call('crm_request_send', **LAURA)
    ids = [r.id for r in rows(app)]
    call('crm_request_accept', id=ids[0], partner=1)
    call('crm_request_decide', ids=[ids[1]], state='unwanted')
    call('crm_request_decide', ids=[ids[2]], state='answered')
    with app.get_session() as s:
        for r in s.query(app.models['CrmRequest']).filter(app.models['CrmRequest'].id != ids[2]):
            r.handled_at = r.handled_at and apptime.now() - timedelta(days=100)
            r.created_at = apptime.now() - timedelta(days=400)
        s.commit()
    asked = call('crm_requests_delete', days=90, which='all')['data']
    assert asked['action'] == 'endpoint' and '2' in asked['confirm'] and len(rows(app)) == 4
    assert call('crm_requests_delete', **asked['params'])['data']['touched'] == ids[:2]
    assert [r.id for r in rows(app)] == ids[2:] and count(app, 'Opportunity') == 1
    assert call('crm_requests_delete', days=90, which='unwanted')['data']['touched'] == []
    assert call('crm_requests_delete', days='many')['status'] == 'error'


def test_who_may_send_reads_nothing(app, ready):
    class Guard(access.Guard):
        def allows(self, permission, context):
            return permission == 'crm_requests.send'

        def allows_undeclared(self, endpoint, context):
            return False

    access.set_guard(Guard())
    kitebase.context.replace({'username': 'anonymous'})
    assert call('crm_request_send', **LAURA)['status'] == 'success'
    assert call('query', query={'table': 'CrmRequest', 'select': ['id']})['status'] == 'error'
    for operation in ('crm_request_accept', 'crm_request_decide', 'crm_requests_old', 'crm_requests_delete'):
        assert call(operation, id=ready, state='unwanted', days=0)['status'] == 'error', operation
    access.GUARD.reset()
    assert [r.state for r in rows(app)] == ['new', 'new']
