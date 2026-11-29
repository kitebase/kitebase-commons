"""
The documents of a record, its fascicolo, on a table that asks for them.

What has to hold: a document is linked only to a table that declares
`dms.links`, and only by whoever may change the record and sees the document;
the fascicolo shows each user the documents they see, so a restricted
container stays its own, and whoever does not use the documents reads those
of the open containers; a file uploaded from the record goes to the place the
table names, as the system's write, or to a container the user chooses, by the
user's rules; the count on each row is the fascicolo's own number; a link
reaches the parents the tables follow, each a link of its own; the link
names the document by uuid, so a rebuild of the documents finds it again, and
the reindex reports a link whose document or record is gone, never removing it.

    (cd commons/demo && uv run pytest -q ../plugins/dms/tests)
"""
import pytest

from kitebase.endpoints import CommandDispatcher
from kitebase.media import UploadedFile

USER, BOARD = ['dms.user'], ['board']
CLERK, VIEWER = ['clerk'], ['viewer']


def call(operation, parameters, roles=(), is_admin=False):
    return CommandDispatcher().send({
        'operation': operation, 'parameters': parameters,
        'context': {'id': 1, 'username': 'x', 'roles': list(roles), 'is_admin': is_admin}})


def ok(operation, parameters, roles=(), is_admin=None):
    reply = call(operation, parameters, roles, not roles if is_admin is None else is_admin)
    assert reply['status'] == 'success', reply
    return reply['data']


def refused(operation, parameters, roles=()):
    reply = call(operation, parameters, roles)
    assert reply['status'] != 'success', reply
    return reply


def upload(container, title, roles=()):
    return ok('dms_upload', {'container': container, 'title': title,
                             'file': UploadedFile(f'{title}.pdf', iter([b'%PDF-1.4 x']))}, roles)


def from_record(params, title='Signed contract', roles=()):
    return call('dms_record_upload', dict(params, file=UploadedFile(
        f'{title}.pdf', iter([b'%PDF-1.4 x'])), title=title), roles,
        is_admin=not roles)


@pytest.fixture
def world(app):
    """Two cases, a document in the open container and one in the restricted."""
    User, Case = app.models['User'], app.models['Case']
    with app.get_session() as s:
        s.add(User(id=1, name='X', username='x', password='x', email='x@example.com'))
        s.add(Case(id=1, name='Rossi'))
        s.add(Case(id=2, name='Bianchi'))
        s.commit()
    ok('dms_container_create', {'id': 'accounts', 'label': 'Accounts'})
    ok('dms_container_create', {'id': 'board', 'label': 'Board'})
    from dms import store
    store.disk_of(app).write_manifest('board', 'Board', True)
    ok('dms_reindex', {})
    return {'invoice': upload('accounts', 'Invoice 12')['uuid'],
            'minutes': upload('board', 'Minutes')['uuid']}


def fascicolo(case, roles=()):
    return [(d['title'], d['role']) for d in
            ok('dms_record', {'model': 'Case', 'id': case}, roles)['documents']]


def test_a_document_is_linked_with_a_role_and_shown_with_its_url(world):
    ok('dms_record_link', {'uuid': world['invoice'], 'model': 'Case', 'id': 1, 'role': 'invoice'})
    reply = ok('dms_record', {'model': 'Case', 'id': '1'})
    assert reply['roles'] == ['contract', 'invoice'] and reply['upload_to'] == 'accounts'
    assert reply['writable'] is True
    [doc] = reply['documents']
    assert (doc['title'], doc['role'], doc['container_id']) == ('Invoice 12', 'invoice', 'accounts')
    assert doc['url'] and doc['linked_by'] == 'X'
    assert fascicolo(2) == []


def test_linked_again_the_role_changes_and_no_twin_is_made(world):
    ok('dms_record_link', {'uuid': world['invoice'], 'model': 'Case', 'id': 1, 'role': 'invoice'})
    ok('dms_record_link', {'uuid': world['invoice'], 'model': 'Case', 'id': 1, 'role': 'contract'})
    assert fascicolo(1) == [('Invoice 12', 'contract')]


def test_unlinked_the_document_stays(app, world):
    ok('dms_record_link', {'uuid': world['invoice'], 'model': 'Case', 'id': 1})
    assert ok('dms_record_unlink', {'uuid': world['invoice'], 'model': 'Case', 'id': 1})['removed'] == 1
    assert fascicolo(1) == []
    assert ok('dms_get', {'uuid': world['invoice']})['envelope']['title'] == 'Invoice 12'


def test_only_a_table_that_asks_for_documents_is_linked(world):
    reply = refused('dms_record_link', {'uuid': world['invoice'], 'model': 'Memo', 'id': 1})
    assert 'not linked' in reply['message']
    refused('dms_record_link', {'uuid': world['invoice'], 'model': 'Nowhere', 'id': 1})
    refused('dms_record', {'model': 'Memo', 'id': 1})


def test_a_restricted_container_stays_its_own_in_the_fascicolo(world):
    for key in ('invoice', 'minutes'):
        ok('dms_record_link', {'uuid': world[key], 'model': 'Case', 'id': 1})
    assert {t for t, _ in fascicolo(1)} == {'Invoice 12', 'Minutes'}
    assert {t for t, _ in fascicolo(1, BOARD + CLERK)} == {'Invoice 12', 'Minutes'}
    assert {t for t, _ in fascicolo(1, USER + CLERK)} == {'Invoice 12'}


def test_who_does_not_use_the_documents_reads_the_open_ones(world):
    """The viewer reads the case, never the explorer."""
    for key in ('invoice', 'minutes'):
        ok('dms_record_link', {'uuid': world[key], 'model': 'Case', 'id': 1})
    reply = ok('dms_record', {'model': 'Case', 'id': 1}, VIEWER)
    assert [d['title'] for d in reply['documents']] == ['Invoice 12']
    assert reply['writable'] is False and reply['can_card'] is False
    assert ok('dms_record', {'model': 'Case', 'id': 1}, USER + CLERK)['can_card'] is True
    refused('dms_get', {'uuid': world['invoice']}, VIEWER)


def test_who_does_not_read_the_record_has_no_fascicolo(world):
    refused('dms_record', {'model': 'Case', 'id': 1}, USER)
    refused('dms_record', {'model': 'Case', 'id': 99})


def test_linking_needs_the_record_writable_and_the_document_seen(world):
    params = {'uuid': world['invoice'], 'model': 'Case', 'id': 1}
    refused('dms_record_link', params, VIEWER)
    ok('dms_record_link', params, CLERK)
    # The minutes are in a container the clerk does not see
    refused('dms_record_link', dict(params, uuid=world['minutes']), USER + CLERK)
    ok('dms_record_link', dict(params, uuid=world['minutes']), BOARD + CLERK)
    refused('dms_record_unlink', params, VIEWER)


def test_an_upload_from_the_record_goes_where_the_table_says(world):
    """The clerk files a document without using the documents: the system
    writes it in `upload_to`, once the case is theirs to change."""
    reply = from_record({'model': 'Case', 'id': 1, 'role': 'contract'}, roles=CLERK)
    assert reply['status'] == 'success', reply
    assert reply['data']['container_id'] == 'accounts'
    assert fascicolo(1, CLERK) == [('Signed contract', 'contract')]
    assert from_record({'model': 'Case', 'id': 1}, roles=VIEWER)['status'] != 'success'


def test_an_upload_into_a_container_chosen_is_judged(world):
    assert from_record({'model': 'Case', 'id': 1, 'container': 'board'},
                       roles=USER + CLERK)['status'] != 'success'
    reply = from_record({'model': 'Case', 'id': 1, 'container': 'board'}, roles=BOARD + CLERK)
    assert reply['status'] == 'success', reply
    assert reply['data']['container_id'] == 'board'


def test_the_records_of_a_document_as_its_card_shows_them(world):
    ok('dms_record_link', {'uuid': world['invoice'], 'model': 'Case', 'id': 1, 'role': 'invoice'})
    ok('dms_record_link', {'uuid': world['invoice'], 'model': 'Case', 'id': 2})
    found = ok('dms_document_links', {'uuid': world['invoice']})
    assert [(r['label'], r['role']) for r in found['links']] == [('Rossi', 'invoice'), ('Bianchi', None)]
    assert found['can_link'] is True
    targets = ok('dms_link_targets', {}, USER + CLERK)
    assert [t['model'] for t in targets] == ['Case', 'Client', 'Step']


def test_the_count_on_each_row_is_the_fascicolo_of_the_user(world):
    for key in ('invoice', 'minutes'):
        ok('dms_record_link', {'uuid': world[key], 'model': 'Case', 'id': 1})

    def counts(roles):
        reply = ok('query', {'format': 'records', 'query': {
            'table': 'Case', 'select': ['id', 'documents'], 'order_by': ['id']}}, roles)
        return [(r['id'], r['documents']) for r in reply]
    assert counts(BOARD + CLERK) == [(1, 2), (2, 0)]
    assert counts(USER + CLERK) == [(1, 1), (2, 0)]
    assert counts(VIEWER) == [(1, 1), (2, 0)]


def test_a_rebuild_finds_the_links_again_and_reports_what_is_gone(app, world):
    ok('dms_record_link', {'uuid': world['invoice'], 'model': 'Case', 'id': 1})
    ok('dms_record_link', {'uuid': world['minutes'], 'model': 'Case', 'id': 2})
    with app.get_session() as s:
        s.query(app.models['Document']).delete()
        s.commit()
    assert fascicolo(1) == []
    ok('dms_reindex', {})
    assert fascicolo(1) == [('Invoice 12', None)]

    ok('dms_trash', {'uuid': world['minutes']})
    with app.get_session() as s:
        s.query(app.models['Case']).filter_by(id=1).delete()
        s.commit()
    problems = {(p['code'], p['path']) for p in ok('dms_reindex', {})['problems']}
    assert ('link_no_document', 'Case 2') in problems
    assert ('link_no_record', 'Case 1') in problems
    with app.get_session() as s:
        assert s.query(app.models['DocumentLink']).count() == 2


# ── Follow: a document reaches the parents its tables name ───────────────────

@pytest.fixture
def chain(app, world):
    """Client Rossi Ltd, its case 1, and step 1 of the case."""
    Client, Case, Step = app.models['Client'], app.models['Case'], app.models['Step']
    with app.get_session() as s:
        s.add(Client(id=1, name='Rossi Ltd'))
        s.get(Case, 1).client_id = 1
        s.add(Step(id=1, name='Survey', case_id=1))
        s.commit()
    return world


def fascicolo_of(model, record_id):
    return [(d['title'], d['role']) for d in
            ok('dms_record', {'model': model, 'id': record_id})['documents']]


def linked(app, uuid):
    with app.get_session() as s:
        return sorted((l.model, l.record_id, l.role) for l in
                      s.query(app.models['DocumentLink']).filter_by(document_uuid=uuid))


def test_a_document_reaches_the_parents_and_theirs(app, chain):
    ok('dms_record_link', {'uuid': chain['invoice'], 'model': 'Step', 'id': 1, 'role': 'invoice'})
    assert linked(app, chain['invoice']) == [
        ('Case', '1', 'invoice'), ('Client', '1', 'invoice'), ('Step', '1', 'invoice')]
    assert fascicolo_of('Client', 1) == [('Invoice 12', 'invoice')]


def test_a_parent_already_linked_keeps_its_role(app, chain):
    ok('dms_record_link', {'uuid': chain['invoice'], 'model': 'Case', 'id': 1, 'role': 'contract'})
    ok('dms_record_link', {'uuid': chain['invoice'], 'model': 'Step', 'id': 1, 'role': 'invoice'})
    assert ('Case', '1', 'contract') in linked(app, chain['invoice'])


def test_each_link_is_taken_away_on_its_own(app, chain):
    ok('dms_record_link', {'uuid': chain['invoice'], 'model': 'Step', 'id': 1})
    ok('dms_record_unlink', {'uuid': chain['invoice'], 'model': 'Step', 'id': 1})
    assert [m for m, _, _ in linked(app, chain['invoice'])] == ['Case', 'Client']


def test_an_upload_from_the_step_reaches_the_client(app, chain):
    """The step names no upload_to: the container is chosen."""
    reply = from_record({'model': 'Step', 'id': 1, 'container': 'accounts', 'role': 'contract'})
    assert reply['status'] == 'success', reply
    assert [m for m, _, _ in linked(app, reply['data']['uuid'])] == ['Case', 'Client', 'Step']


def test_a_parent_not_set_is_not_followed(app, chain):
    with app.get_session() as s:
        s.get(app.models['Case'], 2).client_id = None
        s.commit()
    ok('dms_record_link', {'uuid': chain['invoice'], 'model': 'Case', 'id': 2})
    assert linked(app, chain['invoice']) == [('Case', '2', None)]


# ── Linking from a list: pick, then the role ─────────────────────────────────

def test_linking_from_the_record_picks_from_the_documents_then_asks_the_role(world):
    step = ok('dms_record_pick', {'model': 'Case', 'id': 1})
    assert (step['action'], step['table'], step['param']) == ('pick', 'Document', 'document_id')
    then = step['then']
    assert (then['op'], then['params']) == ('dms_record_role', {'model': 'Case', 'id': '1'})
    with_row = dict(then['params'], document_id=_row_id(world['invoice']))
    dialog = ok('dms_record_role', with_row)
    assert dialog['action'] == 'form' and 'Invoice 12' in dialog['title']
    assert dialog['then']['params'] == {'model': 'Case', 'id': '1', 'uuid': world['invoice']}
    assert ok('dms_record_link', dict(dialog['then']['params'], role='invoice'))['already'] is False


def test_linking_from_the_document_picks_the_record_of_the_table(world):
    menu = ok('dms_link_to', {'uuid': world['invoice']}, USER + CLERK)
    assert menu['action'] == 'choose'
    step = ok('dms_link_to', {'uuid': world['invoice'], 'model': 'Case'}, USER + CLERK)
    assert (step['action'], step['table'], step['key'], step['param']) == ('pick', 'Case', 'id', 'id')
    assert step['then']['params'] == {'uuid': world['invoice'], 'model': 'Case'}


def test_the_role_dialog_shows_the_role_a_link_has(world):
    ok('dms_record_link', {'uuid': world['invoice'], 'model': 'Case', 'id': 1, 'role': 'contract'})
    dialog = ok('dms_record_role', {'uuid': world['invoice'], 'model': 'Case', 'id': 1})
    assert dialog['values']['role'] == 'contract'


def test_linking_again_says_so(world):
    params = {'uuid': world['invoice'], 'model': 'Case', 'id': 1}
    ok('dms_record_link', dict(params, role='invoice'))
    same = ok('dms_record_link', dict(params, role='invoice'))
    assert same['already'] is True and 'already linked to Rossi.' in same['message']
    other = ok('dms_record_link', dict(params, role='contract'))
    assert 'its role is now contract' in other['message']
    none = ok('dms_record_link', params)
    assert 'it has no role now' in none['message']


def _row_id(uuid):
    import kitebase.utils
    app = kitebase.utils.get_app()
    with app.get_session() as s:
        return s.query(app.models['Document'].id).filter_by(uuid=uuid).scalar()


def test_a_list_command_opens_the_fascicolo_on_the_stack(world):
    page = ok('dms_record_open', {'table': 'Case', 'id': 1}, VIEWER)
    assert page == {'action': 'stack_push', 'panel': 'dms_record',
                    'props': {'model': 'Case', 'id': '1', 'heading': 'Rossi'}}
    assert 'Pick a row' in refused('dms_record_open', {'table': 'Case'})['message']
    refused('dms_record_open', {'table': 'Memo', 'id': 1})
    refused('dms_record_open', {'table': 'Case', 'id': 1}, USER)
