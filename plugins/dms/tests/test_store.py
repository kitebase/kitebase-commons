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
import datetime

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
        s.query(app.models['DocumentTagLink']).delete()
        s.query(app.models['DocumentTag']).delete()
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


def test_a_row_pointing_elsewhere_opens_nothing(app, containers):
    """The row is an index: written by hand to point at a reserved file, it
    reaches neither the file nor its URL, and moves nothing."""
    secret = upload('board', 'budget.pdf', b'%PDF secret')['data']
    mine = upload('accounts')['data']
    with app.get_session() as s:
        row = s.query(app.models['Document']).filter_by(uuid=mine['uuid']).one()
        row.path = secret['path']
        s.commit()
    for operation, extra in (('dms_get', {}), ('dms_move', {'container': 'board'}),
                             ('dms_trash', {}), ('dms_update', {'changes': {'title': 'x'}})):
        reply = call(operation, {'uuid': mine['uuid'], **extra}, USER)
        assert reply.get('code') == 404, (operation, reply)
    from dms import store
    assert (store.disk_of(app).root / secret['path']).is_file()
    ok('dms_reindex', {})
    assert ok('dms_get', {'uuid': mine['uuid']}, USER)['path'] == mine['path']


# ── Tags ──────────────────────────────────────────────────────────────────────

def tag_names(app):
    with app.get_session() as s:
        return sorted((t.name, t.proposed) for t in s.query(app.models['DocumentTag']))


def tag_id(app, name):
    with app.get_session() as s:
        return s.query(app.models['DocumentTag']).filter_by(name=name).one().id


def titles_tagged(op, names, roles=USER):
    ids = [tag_id(pytest.app, n) for n in names]
    reply = call('query', {'query': {'table': 'Document', 'select': ['Document.title'],
                                     'order_by': ['Document.title'],
                                     'filters': {'conditions': [{'tags': [op, ids]}]}}}, roles)
    assert reply['status'] == 'success', reply
    return [r[0] for r in reply['data'][1]]


@pytest.fixture
def tagged(app, containers):
    pytest.app = app
    ok('dms_note_create', {'container': 'accounts', 'title': 'A', 'body': '',
                           'meta': {'tags': ['Customers/Riverside', 'to-pay']}})
    ok('dms_note_create', {'container': 'accounts', 'title': 'B', 'body': '',
                           'meta': {'tags': ['customers / riverside / Contracts']}})
    ok('dms_note_create', {'container': 'accounts', 'title': 'C', 'body': '',
                           'meta': {'tags': ['Customers2']}})
    ok('dms_note_create', {'container': 'board', 'title': 'D', 'body': '',
                           'meta': {'tags': ['Board/Dismissals']}})
    ok('dms_reindex', {})


def test_the_envelope_keeps_the_tags_cleaned_and_the_table_follows(app, tagged):
    b = ok('dms_note_create', {'container': 'accounts', 'title': 'E', 'body': '',
                               'meta': {'tags': ['Year / 2026', 'year/2026', 'New']}})
    assert b['envelope']['tags'] == ['Year/2026', 'New']
    assert ('New', False) in tag_names(app) and ('Year/2026', True) in tag_names(app)
    assert call('dms_note_create', {'container': 'accounts', 'title': 'F', 'body': '',
                                    'meta': {'tags': ['a//b']}}, is_admin=True)['code'] == 400


def test_a_tag_filters_as_its_subtree(app, tagged):
    assert titles_tagged('any_of', ['Customers/Riverside']) == ['A', 'B']
    assert titles_tagged('all_of', ['Customers/Riverside', 'to-pay']) == ['A']
    assert titles_tagged('none_of', ['Customers/Riverside']) == ['C']


def test_the_vocabulary_is_seen_through_the_documents(app, tagged):
    def seen(roles):
        reply = call('query', {'query': {'table': 'DocumentTag', 'select': ['DocumentTag.name']}}, roles)
        assert reply['status'] == 'success', reply
        return sorted(r[0] for r in reply['data'][1])
    assert seen(USER) == ['Customers/Riverside', 'Customers2', 'Year/2026',
                          'customers/riverside/Contracts', 'to-pay']
    assert 'Board/Dismissals' in seen(BOARD)


def test_a_tag_nobody_carries_goes_unless_proposed(app, tagged):
    c = next(d for d in rows(app).items() if d[1][2] == 'C')[0]
    ok('dms_update', {'uuid': c, 'changes': {'tags': ['to-pay']}})
    assert 'Customers2' not in [n for n, _ in tag_names(app)]
    ok('dms_trash', {'uuid': c})
    assert ('to-pay', True) in tag_names(app)


def test_the_reindex_reads_the_tags_and_reports_the_bad_ones(app, tagged):
    from dms import store
    disk = store.disk_of(app)
    a = next(d for d in rows(app).items() if d[1][2] == 'A')
    disk.update(a[1][1], {'tags': ['Outside/Tag', 'bad,name']})
    result = ok('dms_reindex', {})
    assert [p['code'] for p in result['problems']] == ['invalid_tag']
    assert titles_tagged('any_of', ['Outside/Tag']) == ['A']
    assert 'to-pay' in [n for n, _ in tag_names(app)]       # proposed, kept


def test_db_writes_nothing_of_the_index(app, tagged):
    a = next(d for d in rows(app).items() if d[1][2] == 'A')[0]
    with app.get_session() as s:
        rid = s.query(app.models['Document']).filter_by(uuid=a).one().id
    for table, data in (('Document', {'title': 'x'}), ('Document', {'tags': []})):
        reply = call('db', {'table': table, 'method': 'update', 'id': rid, 'data': data}, is_admin=True)
        assert reply['code'] == 403, reply


# ── The explorer ──────────────────────────────────────────────────────────────

def nodes(roles=USER, **params):
    reply = call('dms_tree', params, roles)
    assert reply['status'] == 'success', reply
    return reply['data']


def test_the_tag_tree_one_level_at_a_time(app, tagged):
    top = {n['id']: (n['count'], n['leaf']) for n in nodes(source='tags')}
    assert top == {'Customers': (2, False), 'Customers2': (1, True), 'to-pay': (1, True),
                   'Year': (0, False)}
    river = nodes(source='tags', node='customers')
    assert [(n['id'], n['count'], n['leaf']) for n in river] == [('Customers/Riverside', 2, False)]
    reply = call('query', {'query': {'table': 'Document', 'select': ['Document.title'],
                                     'filters': river[0]['filter']}}, USER)
    assert sorted(r[0] for r in reply['data'][1]) == ['A', 'B']


def test_a_reserved_tag_does_not_reach_the_base_role(app, tagged):
    assert 'Board' not in [n['id'] for n in nodes(source='tags')]
    assert 'Board' in [n['id'] for n in nodes(BOARD, source='tags')]
    assert call('dms_tags', {'text': 'boa'}, USER)['data'] == []


def test_suggestions_put_the_proposed_first(app, tagged):
    assert call('dms_tags', {}, USER)['data'][:2] == ['to-pay', 'Year/2026']
    assert call('dms_tags', {'text': 'river'}, USER)['data'] == [
        'Customers/Riverside', 'customers/riverside/Contracts']


def test_the_views_group_by_their_columns(app, tagged):
    top = {n['id']: (n['count'], n['leaf']) for n in nodes(source='views')}
    assert top == {'to_classify': (3, False), 'notes': (3, False), 'all': (3, True)}
    assert [(n['id'], n['count']) for n in nodes(BOARD, source='views', view='notes')] == [
        ('accounts', 3), ('board', 1)]
    assert nodes(source='views', view='notes', path=['accounts']) == []


def test_to_classify_is_each_container_without_a_type(app, tagged):
    first = nodes(BOARD, source='views')[0]
    assert (first['id'], first['label'], first['count']) == ('to_classify', 'To classify', 4)
    level = nodes(BOARD, source='views', view='to_classify')
    assert [(n['id'], n['label'], n['count']) for n in level] == [
        ('accounts', 'Accounts', 3), ('board', 'Board', 1)]
    a = next(d for d in rows(app).items() if d[1][2] == 'A')[0]
    ok('dms_update', {'uuid': a, 'changes': {'type': 'invoice'}})
    assert nodes(BOARD, source='views')[0]['count'] == 3


def test_a_container_chosen_scopes_the_counts_and_the_filters(app, tagged):
    top = {n['id']: n['count'] for n in nodes(BOARD, source='tags', container='board')}
    assert top == {'Board': 1, 'to-pay': 0, 'Year': 0}
    [notes] = [n for n in nodes(BOARD, source='views', container='accounts') if n['id'] == 'notes']
    assert notes['count'] == 3
    assert {'container_id': 'accounts'} in notes['filter']['conditions']


# ── The screens: dialogs, the card, the classification ───────────────────────

def by_title(app, title):
    with app.get_session() as s:
        d = s.query(app.models['Document']).filter_by(title=title).one()
        return d.id, d.uuid


def test_a_dialog_offers_the_containers_the_user_sees(app, containers):
    step = ok('dms_new', {'kind': 'file'}, USER, is_admin=False)
    assert step['action'] == 'form' and step['then']['action'] == 'upload'
    assert '.pdf' in step['then']['accept'] and step['then']['multiple'] is True
    [container] = [f for f in step['view']['layout'][0]['fields'] if f['name'] == 'container']
    assert [c['value'] for c in container['choices']] == ['accounts']
    assert step['values']['container'] == 'accounts'
    note = ok('dms_new', {'kind': 'note', 'container': 'board'}, BOARD, is_admin=False)
    assert note['values']['container'] == 'board' and note['then']['op'] == 'dms_note_create'
    assert note['then']['params'] == {'open': True}
    # What the dialog sends, beside the parameters
    made = ok('dms_link_create', {'container': 'accounts', 'title': 'Site', 'type': 'web',
                                  'url': 'https://example.com', 'tags': ['to-pay']})
    assert made['envelope']['type'] == 'web' and made['envelope']['tags'] == ['to-pay']
    assert 'Site' in made['message']


def test_the_card_reads_and_saves_through_the_envelope(app, tagged):
    rid, uuid = by_title(app, 'A')
    card = ok('dms_card', {'id': rid}, USER, is_admin=False)
    assert card['uuid'] == uuid and card['title'] == 'A'
    assert all(isinstance(t, int) for t in card['tags'])
    assert card['open'] == {'url': uuid, 'how': 'note'}  # a note opens in its page
    assert 'uuid: ' + uuid in card['envelope']
    to_pay = card['tags'][1]            # Customers/Riverside, to-pay: the envelope's order
    saved = ok('dms_card_save', {'id': rid, 'data': dict(card, title='A2', type='memo',
                                                          tags=[to_pay, 'Fresh/One'])},
               USER, is_admin=False)
    assert saved['title'] == 'A2' and saved['digest'] != card['digest']
    from dms import store
    env = store.disk_of(app).read(rows(app)[uuid][1])
    assert env['title'] == 'A2' and env['type'] == 'memo' and env['tags'] == ['to-pay', 'Fresh/One']
    # Saved again on the old reading: refused
    stale = call('dms_card_save', {'data': dict(card, title='A3')}, USER)
    assert stale['code'] == 409, stale


def test_the_card_of_a_reserved_document_does_not_exist_for_the_base_role(app, tagged):
    rid, uuid = by_title(app, 'D')
    assert call('dms_card', {'id': rid}, USER)['code'] == 404
    assert call('dms_card', {'uuid': uuid}, USER)['code'] == 404
    board_tag = ok('dms_card', {'id': rid}, BOARD, is_admin=False)['tags'][0]
    # Nor can its tag be set by key from outside
    a, _ = by_title(app, 'A')
    card = ok('dms_card', {'id': a}, USER, is_admin=False)
    reply = call('dms_card_save', {'data': dict(card, tags=[board_tag])}, USER)
    assert reply['code'] == 400, reply


def test_opening_a_file_inline_only_when_the_browser_runs_nothing(app, containers):
    pdf = upload('accounts', 'a.pdf', title='P')['data']
    assert ok('dms_card', {'uuid': pdf['uuid']})['open']['how'] == 'inline'
    link = ok('dms_link_create', {'container': 'accounts', 'title': 'L', 'url': 'https://example.com'})
    assert ok('dms_card', {'uuid': link['uuid']})['open'] == {'url': 'https://example.com', 'how': 'link'}
    assert call('dms_link_create', {'container': 'accounts', 'title': 'X',
                                    'url': 'javascript:alert(1)'}, is_admin=True)['code'] == 400


def test_classify_rewrites_each_envelope_it_reaches(app, tagged):
    ids = [by_title(app, t)[0] for t in ('A', 'B', 'D')]
    step = ok('dms_classify', {'ids': ids}, USER, is_admin=False)
    assert step['then'] == {'action': 'endpoint', 'op': 'dms_classify_apply', 'params': {'ids': ids}}
    done = ok('dms_classify_apply', {'ids': ids, 'type': 'invoice', 'add': ['Paid'],
                                     'remove': ['to-pay']}, USER, is_admin=False)
    assert sorted(done['touched']) == sorted(ids[:2])        # D is out of reach
    from dms import store
    disk = store.disk_of(app)
    envs = {t: disk.read(next(p for c, p, title, k in rows(app).values() if title == t))
            for t in ('A', 'B', 'D')}
    assert envs['A']['tags'] == ['Customers/Riverside', 'Paid'] and envs['A']['type'] == 'invoice'
    assert envs['B']['tags'] == ['customers/riverside/Contracts', 'Paid']
    assert envs['D'].get('type') is None
    assert call('dms_classify', {'ids': list(range(300))}, USER)['code'] == 400


# ── Notes ─────────────────────────────────────────────────────────────────────

def test_a_note_from_the_dialog_opens_in_its_page(app, containers):
    step = ok('dms_note_create', {'container': 'accounts', 'title': 'Minutes', 'open': True})
    assert step['action'] == 'stack_push' and step['panel'] == 'dms_note'
    note = ok('dms_note', {'uuid': step['props']['uuid']})
    assert note['title'] == 'Minutes' and note['body'] == '' and note['digest']


def test_a_note_is_rendered_with_no_raw_html_and_safe_links(app, containers):
    body = ('# Head\n\n<script>alert(1)</script>\n\n[out](https://example.com) '
            '[bad](javascript:alert(1)) [[Customer:12]]\n\n| a | b |\n|---|---|\n| 1 | 2 |\n')
    made = ok('dms_note_create', {'container': 'accounts', 'title': 'R', 'body': body})
    html = ok('dms_note', {'uuid': made['uuid']})['html']
    assert '<h1>Head</h1>' in html and '<script>' not in html and '&lt;script&gt;' in html
    assert '<a href="https://example.com" target="_blank" rel="noopener noreferrer">out</a>' in html
    assert 'javascript:' not in html.replace('[bad](javascript:alert(1))', '')
    assert 'href="javascript' not in html
    assert '[[Customer:12]]' in html and '<table>' in html


def test_the_page_writes_the_body_only_and_a_stale_one_is_refused(app, containers):
    made = ok('dms_note_create', {'container': 'accounts', 'title': 'W', 'body': 'one',
                                  'meta': {'tags': ['to-pay']}})
    note = ok('dms_note', {'uuid': made['uuid']})
    written = ok('dms_note_write', {'uuid': made['uuid'], 'body': 'two', 'expect': note['digest']})
    after = ok('dms_note', {'uuid': made['uuid']})
    assert after['body'] == 'two' and after['digest'] == written['digest'] != note['digest']
    assert written['envelope']['tags'] == ['to-pay'] and written['envelope']['title'] == 'W'
    stale = call('dms_note_write', {'uuid': made['uuid'], 'body': 'three',
                                    'expect': note['digest']}, is_admin=True)
    assert stale['code'] == 409 and stale['error_type'] == 'Conflict', stale
    link = ok('dms_link_create', {'container': 'accounts', 'title': 'L', 'url': 'https://example.com'})
    assert call('dms_note', {'uuid': link['uuid']}, is_admin=True)['code'] == 400



# ── Who sees a container ──────────────────────────────────────────────────────

def call_as(user_id, operation, parameters, roles):
    return CommandDispatcher().send({
        'operation': operation, 'parameters': parameters,
        'context': {'id': user_id, 'username': f'u{user_id}', 'roles': list(roles), 'is_admin': False}})


@pytest.fixture
def people(app, containers):
    """anna reads accounts, ben does not; a note in each container."""
    User = app.models['User']
    with app.get_session() as s:
        for name in ('anna', 'ben'):
            s.add(User(name=name.title(), username=name, password=name, email=f'{name}@example.com'))
        s.commit()
        ids = {u.username: u.id for u in s.query(User)}
    ok('dms_note_create', {'container': 'accounts', 'title': 'Ledger', 'body': '',
                           'meta': {'tags': ['Ledger/2026']}})
    ok('dms_note_create', {'container': 'board', 'title': 'Minutes', 'body': ''})
    ok('dms_container_readers_set', {'id': 'accounts', 'readers': ['anna']})
    return ids


def titles_as(user_id, roles=USER):
    reply = call_as(user_id, 'query', {'query': {'table': 'Document', 'select': ['Document.title']}}, roles)
    assert reply['status'] == 'success', reply
    return sorted(r[0] for r in reply['data'][1])


def test_a_container_with_readers_is_theirs(app, people):
    from dms import store
    assert store.disk_of(app).read_manifest('accounts')['readers'] == ['anna']
    assert titles_as(people['anna']) == ['Ledger']
    assert titles_as(people['ben']) == []
    # The tree, the tags and the counts follow
    tags = [n['id'] for n in call_as(people['anna'], 'dms_tree', {'source': 'tags'}, USER)['data']]
    assert 'Ledger' in tags
    assert 'Ledger' not in [n['id'] for n in call_as(people['ben'], 'dms_tree', {'source': 'tags'}, USER)['data']]
    # A reader writes there; another user does not reach it
    assert call_as(people['anna'], 'dms_note_create', {'container': 'accounts', 'title': 'N'}, USER)['status'] == 'success'
    assert call_as(people['ben'], 'dms_note_create', {'container': 'accounts', 'title': 'N'}, USER)['code'] in (403, 404)


def test_the_rebuild_reads_the_readers_and_never_opens(app, people):
    from dms import store
    disk = store.disk_of(app)
    disk.write_manifest('accounts', 'Accounts', False, ['anna', 'nobody'])
    result = ok('dms_reindex', {})
    assert [p['code'] for p in result['problems']] == ['unknown_reader']
    assert titles_as(people['anna']) == ['Ledger'] and titles_as(people['ben']) == []
    disk.write_manifest('accounts', 'Accounts', False, ['nobody'])
    ok('dms_reindex', {})
    assert titles_as(people['anna']) == [] and titles_as(people['ben']) == []


def test_no_readers_opens_it_unless_the_manifest_reserves_it(app, people):
    done = ok('dms_container_readers_set', {'id': 'accounts', 'readers': []})
    assert done['restricted'] is False and 'open' in done['message']
    assert titles_as(people['ben']) == ['Ledger']
    done = ok('dms_container_readers_set', {'id': 'board', 'readers': []})
    assert done['restricted'] is True
    assert call('dms_container_readers_set', {'id': 'accounts', 'readers': ['ghost']},
                is_admin=True)['code'] == 400


def test_sharing_asks_its_permission_and_reaches_only_what_one_sees(app, people):
    assert call_as(people['anna'], 'dms_container_readers', {'id': 'accounts'}, USER)['code'] == 403
    step = call_as(people['anna'], 'dms_container_readers', {'id': 'accounts'}, MANAGER)
    assert step['status'] == 'success', step
    [field] = step['data']['view']['layout'][0]['fields']
    assert {c['value'] for c in field['choices']} == {'anna', 'ben'}
    assert step['data']['values']['readers'] == ['anna']
    # board is not hers to see, so not hers to give
    assert call_as(people['anna'], 'dms_container_readers_set',
                   {'id': 'board', 'readers': ['anna']}, MANAGER)['code'] == 404


def test_a_move_asks_when_the_people_who_see_change(app, people):
    ok('dms_note_create', {'container': 'accounts', 'title': 'Draft', 'body': ''})
    ok('dms_container_create', {'id': 'archive', 'label': 'Archive'})
    ids = [by_title(app, t)[0] for t in ('Ledger', 'Draft')]
    step = call_as(people['anna'], 'dms_move_to', {'ids': ids}, USER)
    [field] = step['data']['view']['layout'][0]['fields']
    assert {c['value'] for c in field['choices']} == {'accounts', 'archive'}
    # From Accounts (Anna only) to Archive (open): asked first, nothing moved
    asked = call_as(people['anna'], 'dms_move_apply', {'ids': ids, 'container': 'archive'}, USER)
    assert asked['data']['action'] == 'endpoint' and 'open to whoever' in asked['data']['confirm']
    assert {rows(app)[by_title(app, t)[1]][0] for t in ('Ledger', 'Draft')} == {'accounts'}
    done = call_as(people['anna'], 'dms_move_apply', asked['data']['params'], USER)['data']
    assert sorted(done['touched']) == sorted(ids) and 'moved to Archive' in done['message']
    assert titles_as(people['ben']) == ['Draft', 'Ledger']
    # Between two open containers nothing is asked; uuid and tags travel along
    ok('dms_container_create', {'id': 'misc', 'label': 'Misc'})
    _, uuid = by_title(app, 'Ledger')
    again = call_as(people['ben'], 'dms_move_apply', {'ids': [ids[0]], 'container': 'misc'}, USER)['data']
    assert again['touched'] == [ids[0]]
    assert rows(app)[uuid][0] == 'misc'
    assert ok('dms_card', {'uuid': uuid})['tags']


def test_a_move_reaches_only_where_one_may_create(app, people):
    rid, uuid = by_title(app, 'Minutes')
    assert call_as(people['anna'], 'dms_move_apply', {'ids': [rid], 'container': 'accounts'},
                   USER)['data']['touched'] == []         # Minutes is not hers to see
    ledger, _ = by_title(app, 'Ledger')
    reply = call_as(people['anna'], 'dms_move_apply',
                    {'ids': [ledger], 'container': 'board', 'confirmed': True}, USER)
    assert reply['code'] == 404, reply                    # Board is not hers to reach



def test_an_upload_takes_the_tags_as_the_dialog_sends_them(app, tagged):
    to_pay = next(t for t in ok('dms_card', {'uuid': by_title(app, 'A')[1]})['tags'])
    doc = upload('accounts', 'scan.pdf', tags=[to_pay, 'Inbox/Scans'], type='invoice')['data']
    assert doc['envelope']['tags'] == ['Customers/Riverside', 'Inbox/Scans']
    assert doc['envelope']['type'] == 'invoice' and doc['envelope']['title'] == 'scan.pdf'



# ── Inbound folders ───────────────────────────────────────────────────────────

PDF = b'%PDF-1.4 scan'


def drop(app, root, name, content=PDF, age=120):
    """A file as a scanner leaves it, `age` seconds ago."""
    import os
    import time
    path = app.media.roots[root].provider.base / name
    path.write_bytes(content)
    then = time.time() - age
    os.utime(path, (then, then))
    return path


def test_collecting_makes_documents_and_empties_the_folder(app, people):
    scan = drop(app, 'scans', 'scan-0001.pdf')
    invoice = drop(app, 'invoices', 'Invoice 77.pdf', b'%PDF-1.4 invoice 77')
    drop(app, 'scans', 'scan-0002.pdf.part')                 # still being written
    drop(app, 'scans', '.DS_Store', b'x')                    # hidden
    fresh = drop(app, 'scans', 'scan-0003.pdf', b'%PDF-1.4 three', age=5)
    done = ok('dms_collect', {}, MANAGER, is_admin=False)
    assert done['message'].startswith('2 documents collected')
    by_name = {f['inbound']: f for f in done['folders']}
    assert by_name['scans']['collected'] == 1 and by_name['scans']['waiting'] == 1
    assert not scan.exists() and not invoice.exists() and fresh.exists()
    from dms import store
    envelopes = {e['original_name']: e for e in (
        store.disk_of(app).read(p) for _, p, _, k in rows(app).values() if k == 'file')}
    assert envelopes['scan-0001.pdf']['inbound'] == 'scans' and 'type' not in envelopes['scan-0001.pdf']
    assert envelopes['Invoice 77.pdf']['type'] == 'invoice'
    assert envelopes['Invoice 77.pdf']['tags'] == ['to-pay']
    # Into a container the starter does not see: the sysadmin chose it
    assert {'scan-0001.pdf', 'Invoice 77.pdf'} <= set(titles_as(people['anna']))
    assert titles_as(people['ben']) == []


def test_what_cannot_be_collected_is_set_aside_with_the_reason(app, people):
    drop(app, 'scans', 'first.pdf', b'%PDF-1.4 same')
    ok('dms_collect', {})
    copy = drop(app, 'scans', 'again.pdf', b'%PDF-1.4 same')
    fake = drop(app, 'invoices', 'fake.pdf', b'not a pdf at all')
    huge = drop(app, 'scans', 'huge.pdf', b'%PDF-1.4 ' + b'x' * 2048)
    done = ok('dms_collect', {})
    assert done['message'].startswith('0 documents collected') and '3 files rejected' in done['message']
    for path in (copy, fake, huge):
        assert not path.exists()
        kept = path.parent / '.rejected' / path.name
        assert kept.exists() and kept.with_name(kept.name + '.reason.txt').exists()
    reason = (copy.parent / '.rejected' / 'again.pdf.reason.txt').read_text(encoding='utf-8')
    assert 'already in accounts' in reason
    # A second time: the folder is quiet, the rejected stay apart
    assert ok('dms_collect', {})['message'].startswith('0 documents collected')


def test_collecting_asks_its_permission(app, people):
    assert call_as(people['ben'], 'dms_collect', {}, USER)['code'] == 403



# ── The catalog of the types ──────────────────────────────────────────────────

def types_file(app):
    from dms import store
    path = store.disk_of(app).root / '.types.yaml'
    return yaml.safe_load(path.read_text(encoding='utf-8')) if path.exists() else None


def empty_catalog(app):
    with app.get_session() as s:
        s.query(app.models['DocumentTypeField']).delete()
        s.query(app.models['DocumentType']).delete()
        s.commit()


def test_the_rebuild_fills_an_empty_catalog_from_the_proposed_types(app, containers):
    from dms import store
    empty_catalog(app)
    (store.disk_of(app).root / '.types.yaml').unlink()
    result = ok('dms_reindex', {})
    assert [p['code'] for p in result['problems']] == ['invalid_field']
    on_disk = types_file(app)
    assert list(on_disk) == ['invoice', 'memo', 'web']
    assert [f['code'] for f in on_disk['invoice']['fields']] == ['number', 'date', 'amount']
    # A catalog in use is never filled again; an empty one prefers the file
    on_disk['contract'] = {'label': 'Contract', 'fields': [{'code': 'party', 'label': 'Party'}]}
    (store.disk_of(app).root / '.types.yaml').write_text(yaml.safe_dump(on_disk), encoding='utf-8')
    ok('dms_reindex', {})
    assert len(ok('query', {'query': {'table': 'DocumentType', 'select': ['DocumentType.code']}})[1]) == 3
    empty_catalog(app)
    ok('dms_reindex', {})
    codes = sorted(r[0] for r in ok('query', {'query': {'table': 'DocumentType',
                                                        'select': ['DocumentType.code']}})[1])
    assert codes == ['contract', 'invoice', 'memo', 'web']


def test_a_type_is_written_from_the_interface_and_copied_to_disk(app, people):
    anna = people['anna']
    made = call_as(anna, 'save_tree', {'page': 'documenttype_form', 'root': {
        'op': 'create', 'id': -1, 'values': {'label': 'Building permit'},
        'children': {'fields': [
            {'op': 'create', 'id': -2, 'values': {'label': 'File number', 'sequence': 10}},
            {'op': 'create', 'id': -3, 'values': {'label': 'Phase', 'kind': 'Choice',
                                                  'choices': 'draft\nfiled\n\nfiled\napproved',
                                                  'sequence': 20}}]}}}, MANAGER)
    assert made['status'] == 'success', made
    permit = types_file(app)['building_permit']
    assert permit['label'] == 'Building permit'
    assert permit['fields'] == [
        {'code': 'file_number', 'label': 'File number', 'kind': 'String'},
        {'code': 'phase', 'label': 'Phase', 'kind': 'Choice', 'choices': ['draft', 'filed', 'approved']}]
    with app.get_session() as s:
        t = s.query(app.models['DocumentType']).filter_by(code='building_permit').one()
        type_id = t.id
        field_id = s.query(app.models['DocumentTypeField']).filter_by(code='phase').one().id
    # A code never changes; a label and a kind may
    assert call_as(anna, 'db', {'table': 'DocumentType', 'method': 'update', 'id': type_id,
                                'data': {'code': 'permit'}}, MANAGER)['code'] == 422
    assert call_as(anna, 'db', {'table': 'DocumentTypeField', 'method': 'update', 'id': field_id,
                                'data': {'kind': 'String', 'label': 'Stage'}}, MANAGER)['status'] == 'success'
    assert types_file(app)['building_permit']['fields'][1] == {
        'code': 'phase', 'label': 'Stage', 'kind': 'String'}
    # One code per type; a Choice needs choices
    for data in ({'type_id': type_id, 'label': 'Phase', 'code': 'phase'},
                 {'type_id': type_id, 'label': 'Kind', 'kind': 'Choice'},
                 {'type_id': type_id, 'label': 'x', 'code': '9lives'}):
        reply = call_as(anna, 'db', {'table': 'DocumentTypeField', 'method': 'create', 'data': data}, MANAGER)
        assert reply['code'] == 422, (data, reply)
    # Taken away, and gone from the copy
    assert call_as(anna, 'db', {'table': 'DocumentType', 'method': 'delete', 'id': type_id},
                   MANAGER)['status'] == 'success'
    assert 'building_permit' not in (types_file(app) or {})


def test_the_catalog_is_read_by_the_users_and_written_by_the_managers(app, people):
    ok('dms_reindex', {})
    reply = call_as(people['ben'], 'query', {'query': {'table': 'DocumentTypeField',
                                                       'select': ['DocumentTypeField.code']}}, USER)
    assert reply['status'] == 'success' and len(reply['data'][1]) == 3
    assert call_as(people['ben'], 'db', {'table': 'DocumentType', 'method': 'create',
                                         'data': {'label': 'Mine'}}, USER)['code'] == 403



# ── The fields of a document ──────────────────────────────────────────────────

def test_the_fields_are_read_by_the_kind_their_type_says(app, containers):
    doc = ok('dms_note_create', {'container': 'accounts', 'title': 'I', 'type': 'invoice',
                                 'meta': {'type': 'invoice', 'fields': {
                                     'number': ' AB123 ', 'date': '2026-05-04', 'amount': '1200,50',
                                     'stamp': 'kept as it is'}}})
    assert doc['envelope']['fields'] == {'number': 'AB123', 'date': datetime.date(2026, 5, 4),
                                         'amount': 1200.5, 'stamp': 'kept as it is'}
    reply = call('dms_update', {'uuid': doc['uuid'], 'changes': {'fields': {
        'date': 'May 4th', 'amount': 'much'}}}, is_admin=True)
    assert reply['code'] == 400 and 'Date' in reply['message'] and 'Amount' in reply['message']
    # An empty value goes away; an unknown type is refused
    done = ok('dms_update', {'uuid': doc['uuid'], 'changes': {'fields': {'number': '', 'stamp': 'x'}}})
    assert done['envelope']['fields'] == {'stamp': 'x'}
    assert call('dms_update', {'uuid': doc['uuid'], 'changes': {'type': 'contract'}},
                is_admin=True)['code'] == 400


def test_a_type_taken_away_stays_on_its_documents(app, containers):
    doc = ok('dms_note_create', {'container': 'accounts', 'title': 'M', 'meta': {'type': 'memo'}})
    with app.get_session() as s:
        s.query(app.models['DocumentType']).filter_by(code='memo').delete()
        s.commit()
    done = ok('dms_update', {'uuid': doc['uuid'], 'changes': {'type': 'memo', 'title': 'M2'}})
    assert done['envelope']['type'] == 'memo'
    # Changing type keeps the fields with the same code
    done = ok('dms_update', {'uuid': doc['uuid'], 'changes': {'type': 'invoice',
                                                              'fields': {'number': '7'}}})
    assert done['envelope']['fields'] == {'number': '7'}



def test_a_word_in_the_search_box_finds_the_fields_the_name_and_the_tags(app, containers):
    ok('dms_note_create', {'container': 'accounts', 'title': 'Permit', 'meta': {
        'type': 'invoice', 'fields': {'number': 'AB123'}, 'tags': ['Customers/Riverside']}})
    upload('accounts', 'scan-0042.pdf', title='Untitled')
    def found(text):
        reply = call('query', {'query': {'table': 'Document', 'select': ['Document.title'],
                                         'search': text}}, is_admin=True)
        assert reply['status'] == 'success', reply
        return sorted(r[0] for r in reply['data'][1])
    assert found('ab123') == ['Permit']
    assert found('riverside') == ['Permit']
    assert found('0042') == ['Untitled']


def test_a_search_by_fields_reads_the_envelopes_of_one_type(app, people):
    for title, fields, container in (('One', {'number': 'AB123', 'date': '2026-05-04'}, 'accounts'),
                                     ('Two', {'number': 'AB124', 'date': '2026-05-04'}, 'accounts'),
                                     ('Three', {'number': 'AB123', 'date': '2026-06-01'}, 'board')):
        ok('dms_note_create', {'container': container, 'title': title,
                               'meta': {'type': 'invoice', 'fields': fields}})
    found = call_as(people['anna'], 'dms_search_apply', {'type': 'invoice', 'fields': {
        'number': 'ab12', 'date': '2026-05-04'}}, USER)['data']
    assert found['action'] == 'stack_push' and found['panel'] == 'dms_search_results'
    ids = found['props']['filter']['conditions'][0]['id'][1]
    assert sorted(ids) == sorted(by_title(app, t)[0] for t in ('One', 'Two'))   # Three is Ben's
    one = call_as(people['anna'], 'dms_search_apply', {'type': 'invoice', 'fields': {
        'number': 'AB123'}}, USER)['data']
    assert one['props']['filter']['conditions'][0]['id'][1] == [by_title(app, 'One')[0]]
    none = call_as(people['anna'], 'dms_search_apply', {'type': 'invoice', 'fields': {
        'date': '2027-01-01'}}, USER)['data']
    assert 'No Invoice matches, among 2 read' in none['message']
    assert call_as(people['anna'], 'dms_search_apply', {'fields': {}}, USER)['code'] == 400


# ── The text inside the documents ─────────────────────────────────────────────

def searched(text, roles=(), is_admin=True):
    reply = call('query', {'query': {'table': 'Document', 'select': ['Document.title'],
                                     'search': text}}, roles, is_admin)
    assert reply['status'] == 'success', reply
    return sorted(r[0] for r in reply['data'][1])


def test_a_word_inside_a_pdf_finds_it(app, containers, make_pdf):
    upload('accounts', 'scan-7.pdf', make_pdf(['Northwind Trading', 'Invoice 2026-033']),
           title='Scan 7')
    assert searched('northwind') == ['Scan 7']
    assert searched('north 033') == ['Scan 7']
    assert searched('southwind') == []


def test_the_text_never_shows_what_the_user_may_not_see(app, containers, make_pdf):
    """The index knows no permission: the query that uses its ids does."""
    upload('accounts', 'a.pdf', make_pdf(['Riverside lease']), title='Open')
    upload('board', 'b.pdf', make_pdf(['Riverside lease, the board copy']), title='Reserved')
    assert searched('riverside') == ['Open', 'Reserved']
    assert searched('riverside', USER, is_admin=False) == ['Open']


def test_a_note_is_found_by_its_body_as_it_is_now(app, containers):
    note = ok('dms_note_create', {'container': 'accounts', 'title': 'Minutes',
                                  'body': 'The landlord raises the rent'})
    assert searched('landlord') == ['Minutes']
    ok('dms_note_write', {'uuid': note['uuid'], 'body': 'Nothing about money',
                          'expect': note['digest']})
    assert searched('landlord') == []
    assert searched('money') == ['Minutes']


def test_a_document_in_the_trash_is_not_found(app, containers, make_pdf):
    doc = upload('accounts', 'a.pdf', make_pdf(['Quarterly report']))['data']
    ok('dms_trash', {'uuid': doc['uuid']})
    from dms import store
    assert store.text_index().stamps() == {}


def test_the_reindex_reads_again_only_what_it_lacks(app, containers, make_pdf):
    upload('accounts', 'a.pdf', make_pdf(['Delivery note']), title='A')
    ok('dms_note_create', {'container': 'accounts', 'title': 'B', 'body': 'shelving'})
    ok('dms_link_create', {'container': 'accounts', 'title': 'C', 'url': 'https://example.com'})
    assert ok('dms_reindex', {})['texts'] == 0
    from dms import store
    store.text_index().discard()
    assert searched('delivery') == []
    result = ok('dms_reindex', {})
    assert result['texts'] == 2 and 'texts read' in result['message']
    assert searched('delivery') == ['A'] and searched('shelving') == ['B']


def test_the_format_is_the_extension_of_a_file_or_the_kind(app, containers):
    upload('accounts', 'Scan 0001.PDF')
    ok('dms_note_create', {'container': 'accounts', 'title': 'Memo', 'body': 'x'})
    ok('dms_link_create', {'container': 'accounts', 'title': 'Site', 'url': 'https://example.com'})
    with app.get_session() as s:
        found = sorted(d.format for d in s.query(app.models['Document']))
    assert found == ['link', 'note', 'pdf']


# ── Text files, written in place ──────────────────────────────────────────────

def text_file(name, data):
    reply = upload('accounts', name, data)
    assert reply['status'] == 'success', reply
    return reply['data']['uuid']


def test_a_text_file_opens_as_text_and_carries_the_file_too(app, containers):
    uuid = text_file('notes.txt', b'first line\nsecond line\n')
    card = ok('dms_card', {'uuid': uuid})
    assert card['open']['how'] == 'text' and card['open']['url'] == uuid
    assert card['open']['file']
    text = ok('dms_text', {'uuid': uuid})
    assert text['body'] == 'first line\nsecond line\n' and text['encoding'] == 'utf-8'


def test_a_text_file_is_written_in_its_encoding_and_line_endings(app, containers):
    from dms import store
    uuid = text_file('list.csv', 'Città;Udine\r\nPordenone;10\r\n'.encode('cp1252'))
    text = ok('dms_text', {'uuid': uuid})
    assert text['encoding'] == 'cp1252' and text['body'] == 'Città;Udine\nPordenone;10\n'
    done = ok('dms_text_write', {'uuid': uuid, 'body': text['body'] + 'Gorizia;3\n',
                                 'expect': text['digest']})
    path = store.disk_of(app).root / rows(app)[uuid][1]
    assert path.read_bytes() == 'Città;Udine\r\nPordenone;10\r\nGorizia;3\r\n'.encode('cp1252')
    assert done['digest'] != text['digest']
    assert store.disk_of(app).scan(verify=True).problems == []


def test_a_text_file_changed_since_it_was_read_is_refused(app, containers):
    uuid = text_file('a.txt', b'one\n')
    text = ok('dms_text', {'uuid': uuid})
    ok('dms_text_write', {'uuid': uuid, 'body': 'two\n', 'expect': text['digest']})
    reply = call('dms_text_write', {'uuid': uuid, 'body': 'three\n', 'expect': text['digest']},
                 is_admin=True)
    assert reply['status'] != 'success' and reply['code'] == 409


def test_what_the_encoding_cannot_hold_is_refused(app, containers):
    uuid = text_file('b.csv', 'Città\n'.encode('cp1252'))
    reply = call('dms_text_write', {'uuid': uuid, 'body': 'Città ☃\n'}, is_admin=True)
    assert reply['status'] != 'success' and 'cp1252' in reply['message']


def test_a_text_written_is_searched_by_its_new_words(app, containers):
    uuid = text_file('c.txt', b'brackets\n')
    text = ok('dms_text', {'uuid': uuid})
    ok('dms_text_write', {'uuid': uuid, 'body': 'shelves\n', 'expect': text['digest']})
    from dms import store
    assert store.find_in_text('shelves') and not store.find_in_text('brackets')


def test_only_a_text_file_is_edited_as_text(app, containers):
    uuid = upload('accounts', 'scan.pdf')['data']['uuid']
    assert call('dms_text', {'uuid': uuid}, is_admin=True)['status'] != 'success'


# ── Documents for a page ─────────────────────────────────────────────────────

def png():
    """The smallest PNG: one transparent pixel."""
    import struct
    import zlib

    def chunk(kind, body):
        return (struct.pack('>I', len(body)) + kind + body
                + struct.pack('>I', zlib.crc32(kind + body) & 0xffffffff))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(b'\x00\x00\x00\x00\x00')) + chunk(b'IEND', b''))


def test_the_documents_of_a_tag_come_with_their_urls(app, containers):
    photo = upload('accounts', 'reading-room.png', png(), title='Reading room',
                   tags=['Site/Gallery'])['data']
    ok('dms_note_create', {'container': 'accounts', 'title': 'About', 'body': '',
                           'meta': {'tags': ['Site/Gallery/Notes']}})
    upload('board', 'minutes.png', png(), title='Minutes', tags=['Site/Gallery'])
    upload('accounts', 'other.png', png(), title='Other')

    found = ok('dms_documents', {'tag': 'site/gallery', 'variants': {'thumb': 'thumb'}}, USER,
               is_admin=False)
    assert found['total'] == 2
    assert [d['title'] for d in found['records']] == ['About', 'Reading room']
    image = found['records'][1]
    assert image['uuid'] == photo['uuid'] and image['tags'] == ['Site/Gallery']
    assert image['url'].startswith(f"media/dms/{photo['path']}?e=")
    assert image['thumb'].startswith(f"media/dms/{photo['path']}?v=thumb&")
    assert 'url' not in found['records'][0]

    page = ok('dms_documents', {'tag': 'Site/Gallery', 'kind': 'file', 'limit': 1}, MANAGER)
    assert page['total'] == 2 and len(page['records']) == 1
    assert ok('dms_documents', {'tag': 'Nowhere'}, USER, is_admin=False) == {'records': [], 'total': 0}
    one = ok('dms_documents', {'uuid': photo['uuid']}, USER, is_admin=False)
    assert [d['title'] for d in one['records']] == ['Reading room']
    assert call('dms_documents', {'kind': 'folder'}, USER)['code'] == 400
    assert call('dms_documents', {}, ['website.visitor'])['code'] == 403


# ── The pictures of a note ────────────────────────────────────────────────────

@pytest.mark.parametrize('src, path', [
    ('a.jpg', 'blog/2026/12/a.jpg'), ('../11/a%20b.jpg', 'blog/2026/11/a b.jpg'),
    ('<a b.jpg>', 'blog/2026/12/a b.jpg'), ('../../../staff/a.jpg', None),
    ('../../../../a.jpg', None), ('/a.jpg', None), ('https://example.com/a.jpg', None),
    ('data:image/png;base64,AA', None)])
def test_a_picture_is_named_by_its_path_from_the_note(src, path):
    from dms.pictures import path_of
    assert path_of('blog/2026/12/note.md', src) == path


def test_a_note_shows_the_pictures_of_its_container_and_no_other(app, containers):
    desk = upload('accounts', 'my desk.png', png(), title='My desk')['data']
    other = upload('board', 'plan.png', png(), title='Plan')['data']
    name = desk['path'].split('/')[-1]
    written = f'<{name}>' if ' ' in name else name
    body = (f'![A desk]({written} "Ours")\n\n![Plan](../../../{other["path"]})\n\n'
            '![Gone](gone.png)\n')
    note = ok('dms_note_create', {'container': 'accounts', 'title': 'N', 'body': body})
    page = ok('dms_note', {'uuid': note['uuid']})
    assert page['body'] == body
    assert [p['src'] for p in page['pictures']] == [name]
    assert 'title="Ours"' in page['html'] and page['html'].count('src="media/dms/accounts/') == 1
    assert 'media/dms/board' not in page['html']

    offered = ok('dms_note_pictures', {'uuid': note['uuid']})
    assert [(p['src'], p['label']) for p in offered] == [(name, 'My desk')]
    assert ok('dms_note_pictures', {'uuid': note['uuid'], 'words': 'DESK'}) == offered
    assert ok('dms_note_pictures', {'uuid': note['uuid'], 'words': 'plan'}) == []
