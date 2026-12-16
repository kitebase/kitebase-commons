"""A request from outside, from its arrival to what a person decides of it.

`crm_request_send` is the way in, and the only thing whoever writes from outside
is granted. The others are the commands of the list: Make an opportunity,
Answered, Not wanted, Back to the new ones, Delete the old ones. What is decided
is archived, so the list shows what is still to read; the archive shows the rest
with its state.

An email proves nothing: anyone can write somebody else's. So the partner who has
it is only proposed, to the person who reads the request.
"""
from datetime import timedelta
from typing import Any, Dict, List

from sqlalchemy import func

import kitebase.utils
from kitebase import access, apptime
from kitebase.endpoint_db import handle_create
from kitebase.endpoints import endpoint
from kitebase.errors import Invalid, NotFound
from kitebase.flow import form_view
from kitebase.i18n import _, _f
from kitebase.refs import check_readable

FIELDS = ('name', 'email', 'phone', 'zip', 'city', 'about', 'message')
DECIDED = ('accepted', 'answered', 'unwanted')


def _ids(data: Dict[str, Any]) -> List[Any]:
    """The ticked rows, or the one under the cursor."""
    ids = data.get('ids') or ([data['id']] if data.get('id') is not None else [])
    if not ids:
        raise Invalid(_('Select a request first'))
    return list(ids)


def _done(message: str, touched: List[Any]) -> Dict[str, Any]:
    return {'status': 'success', 'data': {'message': message, 'touched': touched}}


# ── The way in ───────────────────────────────────────────────────────────────

@endpoint('crm_request_send', access='crm_requests.send')
def crm_request_send(data):
    """Leave a request: `name` and `message`, with `email`, `phone`, `zip`, `city`
    and `about` when there are. `campaign` is the name of the campaign it comes
    from, made the first time: whoever calls this for a stranger writes it, as a
    form of the site does among its `params`. It answers nothing."""
    app = kitebase.utils.get_app()
    Request, Campaign = app.models['CrmRequest'], app.models['Campaign']
    values = {k: (str(data[k]).strip() or None) if data.get(k) is not None else None for k in FIELDS}
    for field in ('name', 'message'):
        if not values[field]:
            raise Invalid(_f("'{field}' is needed", field=field))
    for field, value in values.items():
        most = getattr(Request.__table__.columns[field].type, 'length', None)
        if value and most and len(value) > most:
            raise Invalid(_f("'{field}' is longer than {n} characters", field=field, n=most))
    with app.get_session() as session:
        campaign = None
        if data.get('campaign'):
            campaign = session.query(Campaign).filter_by(name=str(data['campaign'])).first()
            if campaign is None:
                campaign = Campaign(name=str(data['campaign']))
                session.add(campaign)
                session.flush()
        session.add(Request(**values, state='new', campaign_id=campaign.id if campaign else None))
        session.commit()


# ── Deciding ─────────────────────────────────────────────────────────────────

def _request(session: Any, request_id: Any) -> Any:
    row = session.get(kitebase.utils.get_app().models['CrmRequest'], request_id)
    if row is None:
        raise NotFound(_f('No {model} {id}', model='CrmRequest', id=request_id))
    access.check_row(session, type(row), row.id, 'update')
    return row


def _decide(row: Any, state: str) -> None:
    row.state = state
    row.handled_at = apptime.now() if state in DECIDED else None
    row.archive() if state in DECIDED else row.unarchive()


def _known(session: Any, email: Any) -> List[Dict[str, Any]]:
    """The partners who have this email and the user may see; a contact stands for
    its company, which is who negotiates."""
    if not email:
        return []
    Partner = kitebase.utils.get_app().models['Partner']
    found: Dict[Any, str] = {}
    for p in (session.query(Partner).filter(func.lower(Partner.email) == email.lower())
              .order_by(Partner.id).limit(5)):
        holder = session.get(Partner, p.parent_id) if p.parent_id else p
        if check_readable('Partner', holder.id):
            found.setdefault(holder.id, holder.name if holder is p
                             else _f('{company}, through {contact}', company=holder.name, contact=p.name))
    return [{'id': k, 'label': v} for k, v in found.items()]


@endpoint('crm_request_accept', access='Opportunity.create')
def crm_request_accept(data):
    """Make an opportunity of a request, `id`. Without a `partner` it answers with
    the choice: those who have its email, or a new one; with it (an id, or `new`)
    it writes the opportunity and opens it."""
    access.check_table('CrmRequest', 'update')
    if len(_ids(data)) != 1 and data.get('id') is None:
        raise Invalid(_('One request at a time: each has its partner'))
    request_id = data['id'] if data.get('id') is not None else _ids(data)[0]
    app = kitebase.utils.get_app()
    with app.get_session() as session:
        row = _request(session, request_id)
        if row.state == 'accepted' and row.opportunity_id:
            raise Invalid(_('This request is an opportunity already'))
        asked = {k: getattr(row, k) for k in (*FIELDS, 'campaign_id')}
        known = _known(session, row.email)

    partner = data.get('partner')
    if partner is None:
        def option(label: str, value: Any) -> Dict[str, Any]:
            return {'label': label, 'then': {'action': 'endpoint', 'op': 'crm_request_accept',
                                             'params': {'id': request_id, 'partner': value}}}
        options = [option(k['label'], k['id']) for k in known]
        if access.can('Partner.create'):
            options.append(option(_f('A new partner: {name}', name=asked['name']), 'new'))
        if not options:
            raise Invalid(_('No partner has this email, and you may not create one'))
        return {'status': 'success', 'data': {
            'action': 'choose', 'title': _('Whose request is it?'), 'options': options}}

    if partner == 'new':
        access.check_table('Partner', 'create')
        made = handle_create(app, app.models['Partner'], {'data': {
            'kind': 'person', 'name': asked['name'], 'email': asked['email'], 'phone': asked['phone'],
            'zip': asked['zip'], 'city': asked['city']}}, app.tables.get('Partner'))
        if made.get('status') != 'success':
            return made
        partner = made['data']['id']
    elif not check_readable('Partner', partner):
        raise NotFound(_f('No {model} {id}', model='Partner', id=partner))

    wrote = ' - '.join(v for v in (asked['name'], asked['email'], asked['phone']) if v)
    made = handle_create(app, app.models['Opportunity'], {'data': {
        'name': f"{asked['about']}: {asked['name']}" if asked['about'] else asked['name'],
        'partner_id': partner, 'campaign_id': asked['campaign_id'],
        'description': f"{wrote}\n\n{asked['message']}"}}, app.tables.get('Opportunity'))
    if made.get('status') != 'success':
        return made
    opportunity = made['data']['id']
    with app.get_session() as session:
        row = _request(session, request_id)
        row.opportunity_id = opportunity
        _decide(row, 'accepted')
        session.commit()
    return {'status': 'success', 'data': {
        'action': 'open_form', 'page': 'opportunity_form', 'id': opportunity,
        'title': _('Opportunity'), 'touched': [request_id]}}


@endpoint('crm_request_decide', access=access.PER_TABLE)
def crm_request_decide(data):
    """Say of the requests ticked, or of the one under the cursor, that they are
    `answered` or `unwanted`, which archives them, or `new` again."""
    access.check_table('CrmRequest', 'update')
    state = data.get('state')
    if state not in ('new', 'answered', 'unwanted'):
        raise Invalid(_f('The state is one of: {values}', values='new, answered, unwanted'))
    touched = []
    with kitebase.utils.get_app().get_session() as session:
        for request_id in _ids(data):
            row = _request(session, request_id)
            # An opportunity is closed where it stands, in the CRM
            if row.state == state or (row.state == 'accepted' and row.opportunity_id):
                continue
            _decide(row, state)
            touched.append(request_id)
        session.commit()
    text = {'new': _f('{n} back among the new ones', n=len(touched)),
            'answered': _f('{n} answered', n=len(touched)),
            'unwanted': _f('{n} not wanted', n=len(touched))}[state]
    return _done(text if touched else _('Nothing to change'), touched)


# ── The old ones ─────────────────────────────────────────────────────────────

@endpoint('crm_requests_old', access='CrmRequest.delete')
def crm_requests_old(data):
    """Ask which of the requests decided on to delete."""
    view, values = form_view('crm_requests_old_form')
    return {'status': 'success', 'data': {
        'action': 'form', 'title': _('Delete the old requests'), 'view': view, 'values': values,
        'then': {'action': 'endpoint', 'op': 'crm_requests_delete'}}}


@endpoint('crm_requests_delete', access='CrmRequest.delete')
def crm_requests_delete(data):
    """Delete the requests decided on more than `days` ago: those `which` says,
    `unwanted` or `all`, never one still new. It says how many first, and deletes
    them when it is called again with `confirmed`."""
    try:
        days = int(data.get('days'))
    except (TypeError, ValueError):
        raise Invalid(_('The days are a number')) from None
    if days < 0:
        raise Invalid(_('The days are a number'))
    states = ('unwanted',) if data.get('which') == 'unwanted' else DECIDED
    Request = kitebase.utils.get_app().models['CrmRequest']
    with kitebase.utils.get_app().get_session() as session:
        rows = (session.query(Request)
                .filter(Request.state.in_(states), Request.handled_at <= apptime.now() - timedelta(days=days))
                .all())
        if not rows:
            return _done(_('There is none so old'), [])
        for row in rows:
            access.check_row(session, Request, row.id, 'delete')
        if data.get('confirmed') is not True:
            return {'status': 'success', 'data': {
                'action': 'endpoint', 'op': 'crm_requests_delete',
                'confirm': _f('Requests to delete: {n}. They cannot be taken back; their opportunities stay.',
                              n=len(rows)),
                'params': {'days': days, 'which': data.get('which'), 'confirmed': True}}}
        touched = [row.id for row in rows]
        for row in rows:
            session.delete(row)
        session.commit()
    return _done(_f('{n} deleted', n=len(touched)), touched)
