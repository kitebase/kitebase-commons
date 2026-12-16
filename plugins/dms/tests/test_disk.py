"""
The DMS on disk, without an application: what has to hold for the format.

Placement under container/yyyy/mm with a suffix on a taken name; the three
kinds and where their envelope lives; the system keys an update never
touches; a conflict when the envelope changed since it was read; move and
trash carrying every member; the scan reading back what was written and
reporting, never repairing, what does not add up; a container with no valid
manifest is restricted; and the module imports nothing of kitebase.

    (cd commons/demo && uv run pytest -q ../plugins/dms/tests)
"""
import ast
import datetime
import importlib.util
from pathlib import Path

import pytest
import yaml

MODULE = Path(__file__).resolve().parents[1] / 'disk.py'
spec = importlib.util.spec_from_file_location('dms_disk_under_test', MODULE)
disk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(disk)

DAY = datetime.date(2026, 11, 25)


@pytest.fixture
def store(tmp_path):
    d = disk.Disk(tmp_path / 'dms')
    d.root.mkdir()
    d.create_container('accounts', 'Accounts')
    d.create_container('board', 'Board', restricted=True)
    return d


def test_imports_nothing_of_kitebase():
    tree = ast.parse(MODULE.read_text(encoding='utf-8'))
    names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    names += [n.module or '' for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    assert not [n for n in names if n.split('.')[0] == 'kitebase']


def test_file_placed_by_month_with_its_envelope(store):
    found = store.add_file('accounts', 'invoice.pdf', [b'%PDF', b'-1'],
                           {'title': 'Invoice 123', 'original_name': 'scan0001.pdf',
                            'tags': ['to-pay', 'Customers/Riverside'],
                            'fields': {'date': DAY, 'amount': 1200.0}}, DAY)
    assert found.path == 'accounts/2026/11/invoice.pdf'
    assert found.container == 'accounts'
    raw = yaml.safe_load((store.root / (found.path + '.meta.yaml')).read_text(encoding='utf-8'))
    assert list(raw)[:2] == ['uuid', 'kind']
    assert raw['kind'] == 'file' and raw['original_name'] == 'scan0001.pdf'
    assert raw['fields']['date'] == DAY
    assert raw['sha256'] == __import__('hashlib').sha256(b'%PDF-1').hexdigest()
    assert store.read(found.path) == raw


def test_taken_name_gets_a_suffix_and_never_overwrites(store):
    a = store.add_file('accounts', 'f.pdf', [b'a'], {}, DAY)
    b = store.add_file('accounts', 'f.pdf', [b'b'], {}, DAY)
    assert b.path.endswith('/f-1.pdf')
    assert (store.root / a.path).read_bytes() == b'a'
    assert a.envelope['uuid'] != b.envelope['uuid']
    assert store.read(a.path)['title'] == 'f'


def test_a_link_does_not_take_the_name_of_a_file(store):
    store.add_file('accounts', 'riverside', [b'x'], {}, DAY)
    link = store.add_link('accounts', 'riverside', 'https://example.com', {'title': 'Sito'}, DAY)
    assert link.path.endswith('/riverside-1')
    assert store.read(link.path)['url'] == 'https://example.com'
    again = store.add_link('accounts', 'riverside', 'https://example.org', {}, DAY)
    assert again.path.endswith('/riverside-2')
    assert (store.root / (again.path + '.meta.yaml')).is_file()


def test_link_schemes(store):
    for url in ('ftp://x', 'javascript:alert(1)', 'file:///etc/passwd', 'http//x'):
        with pytest.raises(disk.DiskError):
            store.add_link('accounts', 'x', url, {}, DAY)
    store.add_link('accounts', 'mail', 'mailto:a@example.com', {}, DAY)


def test_note_keeps_its_envelope_in_front_matter(store):
    note = store.add_note('accounts', 'notes', 'Call [[Customer:12]]\n',
                          {'title': 'Notes', 'tags': ['Year/2026']}, DAY)
    assert note.path.endswith('/notes.md')
    text = (store.root / note.path).read_text(encoding='utf-8')
    assert text.startswith('---\nuuid: ') and text.endswith('---\nCall [[Customer:12]]\n')
    assert not (store.root / (note.path + '.meta.yaml')).exists()
    assert store.read_body(note.path) == 'Call [[Customer:12]]\n'


def test_note_hash_is_the_body_only(store):
    note = store.add_note('accounts', 'n', 'text', {}, DAY)
    store.update(note.path, {'tags': ['other']})
    assert store.scan().problems == []
    store.write_body(note.path, 'new text')
    assert store.read_body(note.path) == 'new text'
    assert store.scan().problems == []


def test_update_keeps_system_keys_and_drops_none(store):
    f = store.add_file('accounts', 'f.pdf', [b'a'], {'type': 'invoice', 'tags': ['x']}, DAY)
    before = store.read(f.path)
    after = store.update(f.path, {'uuid': 'other', 'sha256': '0', 'kind': 'link',
                                  'original_name': 'z', 'title': 'New', 'type': None,
                                  'url': 'https://example.com', 'custom': 1})
    for key in ('uuid', 'sha256', 'kind'):
        assert after[key] == before[key]
    assert after['title'] == 'New' and 'type' not in after and 'url' not in after
    assert after['custom'] == 1     # unknown keys are kept, not judged
    assert store.read(f.path) == after


def test_update_conflict_writes_nothing(store):
    f = store.add_file('accounts', 'f.pdf', [b'a'], {'title': 'A'}, DAY)
    seen = disk.digest(store.read(f.path))
    store.update(f.path, {'title': 'B'}, expect=seen)
    with pytest.raises(disk.Conflict):
        store.update(f.path, {'title': 'C'}, expect=seen)
    assert store.read(f.path)['title'] == 'B'


def test_size_limit_leaves_nothing_behind(store):
    with pytest.raises(disk.DiskError):
        store.add_file('accounts', 'big.bin', [b'x' * 10, b'y' * 10], {}, DAY, max_size=15)
    assert not list((store.root / 'accounts').rglob('big*'))


def test_move_carries_file_and_envelope(store):
    f = store.add_file('accounts', 'c.pdf', [b'a'], {}, DAY)
    store.add_file('board', 'c.pdf', [b'b'], {}, DAY)
    moved = store.move(f.path, 'board')
    assert moved == 'board/2026/11/c-1.pdf'
    assert not (store.root / f.path).exists() and not (store.root / (f.path + '.meta.yaml')).exists()
    assert store.read(moved)['uuid'] == f.envelope['uuid']
    link = store.add_link('accounts', 'l', 'https://example.com', {}, DAY)
    assert store.move(link.path, 'board') == 'board/2026/11/l'
    with pytest.raises(disk.DiskError):
        store.move(moved, 'nobody')


def test_trash_keeps_the_members(store):
    f = store.add_file('accounts', 'c.pdf', [b'a'], {}, DAY)
    where = store.trash(f.path)
    assert where == f"accounts/.trash/{f.envelope['uuid']}"
    assert sorted(p.name for p in (store.root / where).iterdir()) == ['c.pdf', 'c.pdf.meta.yaml']
    assert store.scan().documents == []


def test_paths_stay_inside(store):
    for bad in ('../x', 'accounts/../../x', 'accounts/.trash/x', 'x', '/etc/passwd'):
        with pytest.raises(disk.DiskError):
            store.read(bad)
    for bad in ('.hidden', 'a/b', '', 'x.meta.yaml'):
        with pytest.raises(disk.DiskError):
            store.add_file('accounts', bad, [b''], {}, DAY)
    for bad in ('Maiuscolo', '../x', '.trash', ''):
        with pytest.raises(disk.DiskError):
            store.create_container(bad, 'x')


def test_scan_reads_back_what_was_written(store):
    f = store.add_file('accounts', 'f.pdf', [b'a'], {'tags': ['t']}, DAY)
    n = store.add_note('board', 'n', 'b', {}, DAY)
    link = store.add_link('board', 'l', 'https://example.com', {}, DAY)
    scan = store.scan()
    assert scan.problems == []
    assert {d.path: d.envelope for d in scan.documents} == {
        f.path: store.read(f.path), n.path: store.read(n.path), link.path: store.read(link.path)}
    assert scan.containers['board'] == {'label': 'Board', 'restricted': True, 'readers': [],
                                        'valid': True, 'marks': {}}
    assert scan.containers['accounts']['restricted'] is False


def test_scan_reports_without_repairing(store):
    month = store.root / 'accounts' / '2026' / '11'
    f = store.add_file('accounts', 'f.pdf', [b'a'], {}, DAY)
    gone = store.add_file('accounts', 'gone.pdf', [b'a'], {}, DAY)
    (store.root / gone.path).unlink()
    (store.root / f.path).write_bytes(b'changed')
    month.joinpath('scan.pdf').write_bytes(b'naked')
    month.joinpath('bare.md').write_text('no front matter', encoding='utf-8')
    month.joinpath('bad.pdf').write_bytes(b'x')
    month.joinpath('bad.pdf.meta.yaml').write_text('- not a mapping', encoding='utf-8')
    copy = month / 'copy.pdf'
    copy.write_bytes(b'a')
    envelope = (store.root / (f.path + '.meta.yaml')).read_text(encoding='utf-8')
    copy.with_name('copy.pdf.meta.yaml').write_text(envelope, encoding='utf-8')
    month.joinpath('.f.pdf.tmp').write_bytes(b'temporary')
    before = sorted(p.name for p in month.iterdir())

    problems = {(p.path.rsplit('/', 1)[-1], p.code) for p in store.scan().problems}
    assert problems == {('f.pdf', 'modified'), ('gone.pdf', 'missing_content'),
                        ('scan.pdf', 'naked_file'), ('bare.md', 'naked_note'),
                        ('bad.pdf.meta.yaml', 'invalid_envelope'),
                        ('f.pdf', 'duplicate_uuid')}
    assert sorted(p.name for p in month.iterdir()) == before
    assert not [p for p in store.scan(verify=False).problems if p.code == 'modified']


def test_container_without_manifest_is_restricted(store):
    (store.root / 'archivio').mkdir()
    (store.root / 'rotto').mkdir()
    (store.root / 'rotto' / '.container.yaml').write_text('restricted: maybe', encoding='utf-8')
    scan = store.scan()
    for code in ('archivio', 'rotto'):
        assert scan.containers[code]['restricted'] is True
    assert {(p.path, p.code) for p in scan.problems} == {('archivio', 'no_manifest'), ('rotto', 'no_manifest')}
    assert '.trash' not in store.containers()


def test_the_marks_of_others_stay_in_the_manifest(store):
    store.write_manifest('accounts', 'Accounts', False, marks={'blog': True})
    store.write_manifest('accounts', 'Accounts', False, ['anna'])
    assert store.read_manifest('accounts')['marks'] == {'blog': True}
    store.write_manifest('accounts', 'Accounts', False, marks={})
    assert store.read_manifest('accounts')['marks'] == {}


def test_the_manifest_names_the_readers(store):
    store.write_manifest('accounts', 'Accounts', False, ['anna', 'ben', 'anna'])
    manifest = store.read_manifest('accounts')
    assert manifest['readers'] == ['anna', 'ben'] and manifest['restricted'] is False
    store.write_manifest('accounts', 'Accounts', False, [])
    text = (store.root / 'accounts' / '.container.yaml').read_text(encoding='utf-8')
    assert 'readers' not in text
    (store.root / 'accounts' / '.container.yaml').write_text('label: A\nreaders: anna\n', encoding='utf-8')
    assert store.read_manifest('accounts')['restricted'] is True     # not a list: invalid, restricted
