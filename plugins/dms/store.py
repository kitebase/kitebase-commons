"""The DMS between the disk and the tables: every write goes through here.

The order of a write is fixed. A new document's row is added and flushed
first, uncommitted, so the record rule of `Document.create` is judged on it
before anything touches the disk; then the file and its envelope; then the
row is completed and committed. A crash after the disk and before the commit
leaves an envelope with no row, which `reindex` brings back. A change locks
the row, rewrites the envelope and then the row: the envelope wins.

The checks are the user's: a row outside `Document.read` does not exist for
them (NotFound), one outside the action's condition is refused (403), as in
the `db` endpoint. `reindex` is the work of the system, and reads the disk
whole.
"""
import threading
from collections import defaultdict
from contextlib import contextmanager
from typing import Any, Dict, Iterator, Optional

import kitebase.utils
from kitebase import access, apptime, media
from kitebase.errors import Conflict, Invalid, NotFound
from kitebase.i18n import _f

from dms import disk as fmt

ROOT = 'dms'

# What a client may change in an envelope; the rest is the system's.
EDITABLE = ('title', 'type', 'tags', 'fields', 'url')

# The files a document may be, when the application names none (`dms.accept`).
ACCEPT = ('pdf', 'jpg', 'jpeg', 'png', 'gif', 'webp', 'tif', 'tiff', 'heic',
          'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx', 'odt', 'ods', 'odp',
          'txt', 'csv', 'md', 'eml', 'xml', 'json', 'zip')
MAX_SIZE = '100MB'

# One lock per document in this process: SQLite has no SELECT FOR UPDATE, and
# the envelope is read, changed and written back. Postgres also locks the row.
_LOCKS: Dict[str, threading.Lock] = defaultdict(threading.Lock)


def options(app: Any) -> Dict[str, Any]:
    """The `dms:` section of the application's config.yaml, with its defaults."""
    found = (getattr(app.plugins, 'config', None) or {}).get('dms') or {}
    return {'accept': tuple(found.get('accept') or ACCEPT),
            'max_size': media.parse_size(found.get('max_size') or MAX_SIZE)}


def disk_of(app: Any) -> fmt.Disk:
    roots = app.media.roots if app.media is not None else {}
    if ROOT not in roots or not isinstance(roots[ROOT].provider, media.FsProvider):
        raise Invalid("The documents need a media root 'dms' of type fs in config.yaml")
    return fmt.Disk(roots[ROOT].provider.base)


@contextmanager
def _locked(uuid: str) -> Iterator[None]:
    with _LOCKS[uuid]:
        yield


def _models(app: Any):
    return app.models['Container'], app.models['Document']


def _mime(found: fmt.Found) -> Optional[str]:
    kind = found.envelope['kind']
    if kind == 'note':
        return 'text/markdown'
    if kind == 'link':
        return None
    return media.mime_type(found.envelope.get('original_name') or found.path)


def row_values(store: fmt.Disk, found: fmt.Found) -> Dict[str, Any]:
    """The columns of a Document row, from what the disk says."""
    env = found.envelope
    content = store.root / found.path
    size = content.stat().st_size if env['kind'] != 'link' and content.exists() else None
    return {
        'uuid': env['uuid'], 'kind': env['kind'],
        'title': str(env.get('title') or found.path.rsplit('/', 1)[-1])[:200],
        'type': env.get('type'), 'container_id': found.container, 'path': found.path,
        'url': env.get('url'), 'original_name': env.get('original_name'),
        'mime': _mime(found), 'size': size, 'sha256': env.get('sha256'),
    }


def _apply(row: Any, values: Dict[str, Any]) -> bool:
    changed = False
    for key, value in values.items():
        if getattr(row, key) != value:
            setattr(row, key, value)
            changed = True
    return changed


def _find(session: Any, uuid: str, action: str, lock: bool = False) -> Any:
    """The Document row the user reaches by `uuid`, judged for `action`."""
    _, Document = _models(kitebase.utils.get_app())
    query = session.query(Document).filter(Document.uuid == str(uuid))
    if lock:
        query = query.with_for_update()
    row = query.one_or_none()
    if row is None or not access.row_visible(session, Document, row.id):
        raise NotFound(f'No document {uuid}')
    access.check_row(session, Document, row.id, action)
    return row


def _clean_meta(meta: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: v for k, v in (meta or {}).items() if k in EDITABLE and k != 'url'}
    if 'title' in out and (not isinstance(out['title'], str) or not out['title'].strip()):
        raise Invalid('A document needs a title')
    return out


# ── Containers ────────────────────────────────────────────────────────────────

def create_container(code: str, label: str) -> Dict[str, Any]:
    """A new container, open: only the manifest makes one restricted."""
    app = kitebase.utils.get_app()
    Container, _ = _models(app)
    if not isinstance(label, str) or not label.strip():
        raise Invalid('A container needs a label')
    store = disk_of(app)
    with app.get_session() as session:
        if session.get(Container, code) is not None:
            raise Conflict(f'Container {code!r} exists')
        try:
            store.create_container(code, label.strip())
        except fmt.DiskError as e:
            raise Invalid(str(e))
        session.add(Container(id=code, label=label.strip(), restricted=False))
        session.commit()
    return {'id': code, 'label': label.strip(), 'restricted': False}


# ── Documents ─────────────────────────────────────────────────────────────────

def _create(container: str, kind: str, title: str, write) -> Dict[str, Any]:
    """Add the row, judge it, write the disk, complete the row: see the module."""
    app = kitebase.utils.get_app()
    Container, Document = _models(app)
    store = disk_of(app)
    uuid = fmt.new_uuid()
    with app.get_session() as session:
        if session.get(Container, container) is None:
            raise NotFound(f'No container {container!r}')
        row = Document(uuid=uuid, kind=kind, title=title[:200], container_id=container,
                       path=f'{container}/.pending/{uuid}')
        session.add(row)
        session.flush()
        access.check_row(session, Document, row.id, 'create')
        try:
            found = write(store, uuid)
        except fmt.DiskError as e:
            raise Invalid(str(e))
        _apply(row, row_values(store, found))
        session.commit()
        return describe(app, store, row, found.envelope)


def add_file(container: str, upload: Any, meta: Dict[str, Any]) -> Dict[str, Any]:
    app = kitebase.utils.get_app()
    opts = options(app)
    meta = _clean_meta(meta)
    meta['original_name'] = upload.filename.replace('\\', '/').rsplit('/', 1)[-1]
    name = media.sanitize_name(upload.filename)
    chunks = media.checked_upload('file', opts['accept'], upload)
    title = meta.get('title') or meta['original_name']
    meta['title'] = title
    return _create(container, 'file', title, lambda store, uuid: store.add_file(
        container, name, chunks, meta, apptime.today(), opts['max_size'], uuid))


def add_note(container: str, title: str, body: str, meta: Dict[str, Any]) -> Dict[str, Any]:
    meta = _clean_meta(dict(meta or {}, title=title))
    if not isinstance(body, str):
        raise Invalid('The body of a note is text')
    name = media.sanitize_name(meta['title'])
    return _create(container, 'note', meta['title'], lambda store, uuid: store.add_note(
        container, name, body, meta, apptime.today(), uuid))


def add_link(container: str, title: str, url: str, meta: Dict[str, Any]) -> Dict[str, Any]:
    meta = _clean_meta(dict(meta or {}, title=title))
    name = media.sanitize_name(meta['title'])
    return _create(container, 'link', meta['title'], lambda store, uuid: store.add_link(
        container, name, url, meta, apptime.today(), uuid))


def describe(app: Any, store: fmt.Disk, row: Any, envelope: Dict[str, Any],
             body: Optional[str] = None) -> Dict[str, Any]:
    """A document as the client reads it: the row, the envelope, its digest,
    and a signed URL to open it (a link's own URL for a link)."""
    out = {
        'id': row.id, 'uuid': row.uuid, 'kind': row.kind, 'container_id': row.container_id,
        'path': row.path, 'mime': row.mime, 'size': row.size,
        'envelope': envelope, 'digest': fmt.digest(envelope),
    }
    if row.kind == 'link':
        out['url'] = row.url
    else:
        out['url'] = app.media.url(f'{ROOT}:{row.path}')
    if body is not None:
        out['body'] = body
    return out


def get(uuid: str) -> Dict[str, Any]:
    app = kitebase.utils.get_app()
    store = disk_of(app)
    with app.get_session() as session:
        row = _find(session, uuid, 'read')
        try:
            envelope = store.read(row.path)
            body = store.read_body(row.path) if row.kind == 'note' else None
        except (fmt.DiskError, OSError) as e:
            raise NotFound(f'Document {uuid} is not on disk ({e}): run the reindex')
        return describe(app, store, row, envelope, body)


def update(uuid: str, changes: Dict[str, Any], expect: Optional[str] = None) -> Dict[str, Any]:
    """Change the envelope, then the row. `expect` is the digest read before."""
    changes = {k: v for k, v in (changes or {}).items() if k in EDITABLE}
    if 'title' in changes:
        _clean_meta({'title': changes['title']})
    app = kitebase.utils.get_app()
    store = disk_of(app)
    with _locked(uuid), app.get_session() as session:
        row = _find(session, uuid, 'update', lock=True)
        try:
            envelope = store.update(row.path, changes, expect)
        except fmt.Conflict as e:
            raise Conflict(str(e))
        except (fmt.DiskError, ValueError) as e:
            raise Invalid(str(e))
        _apply(row, row_values(store, fmt.Found(row.path, envelope)))
        session.commit()
        return describe(app, store, row, envelope)


def write_body(uuid: str, body: str, expect: Optional[str] = None) -> Dict[str, Any]:
    if not isinstance(body, str):
        raise Invalid('The body of a note is text')
    app = kitebase.utils.get_app()
    store = disk_of(app)
    with _locked(uuid), app.get_session() as session:
        row = _find(session, uuid, 'update', lock=True)
        try:
            envelope = store.write_body(row.path, body, expect)
        except fmt.Conflict as e:
            raise Conflict(str(e))
        except fmt.DiskError as e:
            raise Invalid(str(e))
        _apply(row, row_values(store, fmt.Found(row.path, envelope)))
        session.commit()
        return describe(app, store, row, envelope, body)


def move(uuid: str, container: str) -> Dict[str, Any]:
    """Move to another container: the row may change there (update) and the
    document may be created there (create), both judged before the disk moves."""
    app = kitebase.utils.get_app()
    Container, Document = _models(app)
    store = disk_of(app)
    with _locked(uuid), app.get_session() as session:
        row = _find(session, uuid, 'update', lock=True)
        if row.container_id == container:
            return describe(app, store, row, store.read(row.path))
        if session.get(Container, container) is None:
            raise NotFound(f'No container {container!r}')
        row.container_id = container
        session.flush()
        access.check_row(session, Document, row.id, 'create')
        try:
            row.path = store.move(row.path, container)
        except fmt.DiskError as e:
            raise Invalid(str(e))
        session.commit()
        return describe(app, store, row, store.read(row.path))


def trash(uuid: str) -> Dict[str, Any]:
    app = kitebase.utils.get_app()
    store = disk_of(app)
    with _locked(uuid), app.get_session() as session:
        row = _find(session, uuid, 'delete', lock=True)
        try:
            where = store.trash(row.path)
        except fmt.DiskError as e:
            raise Invalid(str(e))
        session.delete(row)
        session.commit()
        return {'uuid': uuid, 'trash': where}


# ── The rebuild ───────────────────────────────────────────────────────────────

def reindex(verify: bool = True) -> Dict[str, Any]:
    """Align the tables with the disk: rows added, changed and removed by uuid,
    never emptied and reloaded. What does not add up is reported, not repaired."""
    app = kitebase.utils.get_app()
    Container, Document = _models(app)
    store = disk_of(app)
    scan = store.scan(verify=verify)
    counts = {'added': 0, 'updated': 0, 'removed': 0}
    with access.system(), app.get_session() as session:
        rows = {c.id: c for c in session.query(Container)}
        for code, manifest in scan.containers.items():
            values = {'label': manifest['label'][:120], 'restricted': manifest['restricted']}
            if code in rows:
                _apply(rows[code], values)
            else:
                session.add(Container(id=code, **values))
        session.flush()

        docs = {d.uuid: d for d in session.query(Document)}
        found = set()
        for item in scan.documents:
            found.add(item.envelope['uuid'])
            values = row_values(store, item)
            row = docs.get(values['uuid'])
            if row is None:
                session.add(Document(**values))
                counts['added'] += 1
            elif _apply(row, values):
                counts['updated'] += 1
        for uuid, row in docs.items():
            if uuid not in found:
                session.delete(row)
                counts['removed'] += 1
        session.flush()

        for code, row in rows.items():
            if code not in scan.containers and not session.query(Document).filter(
                    Document.container_id == code).first():
                session.delete(row)
        session.commit()
    problems = [{'path': p.path, 'code': p.code, 'detail': p.detail} for p in scan.problems]
    message = _f('{documents} documents in {containers} containers: {added} added, '
                 '{updated} changed, {removed} removed.',
                 documents=len(scan.documents), containers=len(scan.containers), **counts)
    if problems:
        shown = '\n'.join(f"{p['path']}: {p['detail']}" for p in problems[:20])
        more = len(problems) - 20
        message += '\n' + _f('To look at ({count}):', count=len(problems)) + '\n' + shown
        if more > 0:
            message += '\n' + _f('and {count} more', count=more)
    return {**counts, 'containers': len(scan.containers), 'documents': len(scan.documents),
            'problems': problems, 'message': message}

