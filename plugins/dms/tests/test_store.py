"""
The documents through the dispatcher, on an application with the DMS alone.

What has to hold: a write reaches the disk and the row, the envelope first;
the digest stops a change made on a stale reading; a move and a trash carry
the files; the reindex rebuilds the tables from the disk alone, adding,
updating and removing by uuid, and reads `restricted` from the manifest;
the base role sees, creates and changes only in open containers, a
restricted container is reached only by the role that names it, and a
document out of reach does not exist (404) rather than being refused.

    (cd commons/demo && uv run pytest -q ../plugins/dms/tests)
"""
import pytest
import yaml

from kitebase.endpoints import CommandDispatcher
from kitebase.media import UploadedFile

USER = ['dms.user']
MANAGER = ['dms.manager']
BOARD = ['board']


def call(operation, parameters, roles=(), is_admin=False):
    return CommandDispatcher().send({
        'operation': operation, 'parameters': parameters,
        'context': {'id': 1, 'username': 'x', 'roles': list(roles), 'is_admin': is_admin}})


def ok(operation, parameters, roles=(), is_admin=True):
    reply = call(operation, parameters, roles, is_admin)
    assert reply['status'] == 'success', reply
    return reply['data']


def upload(container, name='invoice.pdf', content=b'%PDF-1.4 x', roles=(), is_admin=True, **meta):
    return call('dms_upload', {'container': container, **meta,
                               'file': UploadedFile(name, iter([content]))}, roles, is_admin)


@pytest.fixture
def containers(app):
    ok('dms_container_create', {'id': 'accounts', 'label': 'Accounts'})
    ok('dms_container_create', {'id': 'board', 'label': 'Board'})
    from dms import store
    store.disk_of(app).write_manifest('board', 'Board', True)
    ok('dms_reindex', {})


def rows(app):
    with app.get_session() as s:
        return {d.uuid: (d.container_id, d.path, d.title, d.kind)
                for d in s.query(app.models['Document'])}


def test_upload_writes_disk_and_row(app, containers):
    reply = upload('accounts', 'Scan 0001.PDF', title='Invoice 123')
    assert reply['status'] == 'success', reply
    doc = reply['data']
    assert doc['path'] == f"accounts/{doc['path'].split('/', 1)[1]}"
    assert doc['path'].endswith('/Scan-0001.pdf')
    assert doc['envelope']['original_name'] == 'Scan 0001.PDF'
    assert doc['envelope']['title'] == 'Invoice 123'
    assert doc['mime'] == 'application/pdf' and doc['size'] == 10
    assert '/dms/' in doc['url'] or 'dms' in doc['url']
    assert rows(app)[doc['uuid']] == ('accounts', doc['path'], 'Invoice 123', 'file')


def test_upload_refused_leaves_nothing(app, containers):
    assert upload('accounts', 'virus.exe', b'MZ')['status'] != 'success'
    assert upload('accounts', 'big.pdf', b'%PDF' + b'x' * 2000)['status'] != 'success'
    assert upload('nobody')['status'] != 'success'
    assert rows(app) == {}
    from dms import store
    assert store.disk_of(app).scan().documents == []


def test_note_and_link(app, containers):
    note = ok('dms_note_create', {'container': 'accounts', 'title': 'Meeting notes',
                                  'body': 'Call Riverside\n', 'meta': {'tags': ['Customers/Riverside']}})
    assert note['path'].endswith('/Meeting-notes.md')
    assert ok('dms_get', {'uuid': note['uuid']})['body'] == 'Call Riverside\n'
    written = ok('dms_note_write', {'uuid': note['uuid'], 'body': 'Done', 'expect': note['digest']})
    assert written['body'] == 'Done'
    link = ok('dms_link_create', {'container': 'accounts', 'title': 'Riverside site',
                                  'url': 'https://example.com'})
    assert link['url'] == 'https://example.com'
    assert call('dms_link_create', {'container': 'accounts', 'title': 'x',
                                    'url': 'file:///etc/passwd'}, is_admin=True)['status'] != 'success'


def test_update_and_conflict(app, containers):
    doc = upload('accounts')['data']
    changed = ok('dms_update', {'uuid': doc['uuid'], 'expect': doc['digest'],
                                'changes': {'title': 'New', 'type': 'invoice',
                                            'tags': ['to-pay'], 'uuid': 'x', 'sha256': 'y'}})
    assert changed['envelope']['uuid'] == doc['uuid']
    assert changed['envelope']['sha256'] == doc['envelope']['sha256']
    assert changed['envelope']['tags'] == ['to-pay']
    assert rows(app)[doc['uuid']][2] == 'New'
    stale = call('dms_update', {'uuid': doc['uuid'], 'expect': doc['digest'],
                                'changes': {'title': 'Other'}}, is_admin=True)
    assert stale['status'] != 'success' and stale.get('code') == 409, stale
    assert ok('dms_get', {'uuid': doc['uuid']})['envelope']['title'] == 'New'
    assert call('dms_update', {'uuid': doc['uuid'], 'changes': {'title': ' '}},
                is_admin=True)['status'] != 'success'


def test_move_and_trash(app, containers):
    doc = upload('accounts')['data']
    moved = ok('dms_move', {'uuid': doc['uuid'], 'container': 'board'})
    assert moved['path'].startswith('board/') and moved['container_id'] == 'board'
    assert rows(app)[doc['uuid']][:2] == ('board', moved['path'])
    gone = ok('dms_trash', {'uuid': doc['uuid']})
    assert gone['trash'] == f"board/.trash/{doc['uuid']}"
    assert rows(app) == {}
    assert call('dms_get', {'uuid': doc['uuid']}, is_admin=True).get('code') == 404


def test_reindex_rebuilds_from_disk(app, containers):
    a = upload('accounts')['data']
    b = ok('dms_note_create', {'container': 'board', 'title': 'Reserved', 'body': 'x'})
    before = rows(app)
    with app.get_session() as s:
        s.query(app.models['Document']).delete()
        s.query(app.models['Container']).delete()
        s.commit()
    result = ok('dms_reindex', {})
    assert result['added'] == 2 and result['problems'] == []
    assert rows(app) == before
    with app.get_session() as s:
        assert s.get(app.models['Container'], 'board').restricted is True

    from dms import store
    disk = store.disk_of(app)
    disk.update(a['path'], {'title': 'From outside'})
    disk.trash(b['path'])
    (disk.root / 'accounts' / 'bare.pdf').write_bytes(b'x')
    result = ok('dms_reindex', {})
    assert (result['updated'], result['removed']) == (1, 1)
    assert rows(app)[a['uuid']][2] == 'From outside'
    assert [p['code'] for p in result['problems']] == ['naked_file']


def test_base_role_sees_open_containers_only(app, containers):
    open_doc = upload('accounts')['data']
    reserved = upload('board')['data']
    listed = call('query', {'query': {
        'table': 'Document', 'select': ['Document.uuid']}}, USER)
    assert listed['status'] == 'success', listed
    assert [r[0] for r in listed['data'][1]] == [open_doc['uuid']]
    assert call('dms_get', {'uuid': reserved['uuid']}, USER).get('code') == 404
    assert call('dms_get', {'uuid': open_doc['uuid']}, USER)['status'] == 'success'
    assert upload('board', roles=USER, is_admin=False).get('code') == 403
    assert call('dms_move', {'uuid': open_doc['uuid'], 'container': 'board'}, USER).get('code') == 403
    assert rows(app)[open_doc['uuid']][0] == 'accounts'
    assert call('dms_trash', {'uuid': reserved['uuid']}, USER).get('code') == 404
    assert call('dms_reindex', {}, USER).get('code') == 403
    assert call('dms_container_create', {'id': 'x', 'label': 'X'}, USER).get('code') == 403


def test_restricted_role_reaches_its_container(app, containers):
    reserved = upload('board')['data']
    assert call('dms_get', {'uuid': reserved['uuid']}, BOARD)['status'] == 'success'
    assert upload('board', roles=BOARD, is_admin=False)['status'] == 'success'
    assert ok('dms_update', {'uuid': reserved['uuid'], 'changes': {'title': 'T'}}, BOARD,
              is_admin=False)['envelope']['title'] == 'T'
    containers_seen = call('query', {'query': {
        'table': 'Container', 'select': ['Container.id']}}, BOARD)['data'][1]
    assert sorted(r[0] for r in containers_seen) == ['accounts', 'board']


def test_manager_creates_open_containers(app, containers):
    created = ok('dms_container_create', {'id': 'projects', 'label': 'Projects'}, MANAGER, is_admin=False)
    assert created['restricted'] is False
    from dms import store
    manifest = yaml.safe_load((store.disk_of(app).root / 'projects' / '.container.yaml').read_text(encoding='utf-8'))
    assert manifest == {'label': 'Projects', 'restricted': False}
    assert call('dms_container_create', {'id': 'projects', 'label': 'Again'},
                MANAGER).get('code') == 409
    assert call('dms_container_create', {'id': 'Not Valid', 'label': 'X'}, MANAGER).get('code') == 400
