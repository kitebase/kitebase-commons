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

The row is an index, not the truth: before anything touches the disk, the
envelope at the row's path must carry the row's uuid, inside the row's
container. A row that says otherwise, gone stale or written by hand, opens
nothing until the reindex has aligned it.
"""
import datetime
import logging
import threading
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Set, Tuple

import kitebase.refsets
import kitebase.utils
from kitebase import access, apptime, media
from kitebase.errors import Conflict, Invalid, NotFound
from kitebase.i18n import _f
from kitebase.search_sources import register_search_source
from sqlalchemy import select
from tags.model import clean_name, name_error, name_key

from dms import disk as fmt
from dms import extract
from dms.textindex import TextIndex

ROOT = 'dms'

# The words inside the documents (textindex.py): with the application, beside
# its config.yaml, never in the dms root, which may be a network share.
TEXT_INDEX = 'dms-index/text.sqlite'

log = logging.getLogger(__name__)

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
            'max_size': media.parse_size(found.get('max_size') or MAX_SIZE),
            'proposed_tags': list(found.get('proposed_tags') or []),
            'views': list(found.get('views') or []),
            'inbound': dict(found.get('inbound') or {}),
            'types': dict(found.get('types') or {}),
            'settle': int(found.get('inbound_settle', 60))}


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
        'mime': _mime(found), 'format': format_of(env, found.path),
        'size': size, 'sha256': env.get('sha256'),
        'search_text': search_text(env),
        **field_columns('Document', env.get('fields')),
    }


def field_columns(table: str, fields: Any) -> Dict[str, Any]:
    """The columns of `table` that hold a key of the disk: a plugin adds one with
    `dms.field: <key>`, to sort and filter by it. On Document it is a field of the
    envelope, on Container a mark of the manifest. Like the rest of the row it is only
    an index, and a value that does not fit its column is left out."""
    fields = fields if isinstance(fields, dict) else {}
    out: Dict[str, Any] = {}
    for column in kitebase.utils.get_app().tables[table].effective_columns:
        key, kind = column.attributes.get('dms.field'), column.attributes.get('type')
        if not key:
            continue
        value = fields.get(key)
        if kind == 'Date':
            try:
                value = datetime.date.fromisoformat(str(value)[:10])
            except ValueError:
                value = None
        elif kind == 'Boolean':
            value = value is True
        elif value is not None:
            value = str(value)[:column.attributes.get('length')]
        out[column.name] = value
    return out


def format_of(envelope: Dict[str, Any], path: str) -> Optional[str]:
    """What a document is at a glance: a note, a link, or a file by the
    extension it came with (the stored name may have lost it)."""
    if envelope['kind'] != 'file':
        return envelope['kind']
    name = envelope.get('original_name') or path.rsplit('/', 1)[-1]
    ext = Path(name).suffix.lstrip('.').lower()
    return ext[:10] or None


def search_text(envelope: Dict[str, Any]) -> Optional[str]:
    """What the search box finds besides the title: the values of the fields,
    the name the file came with, the tags."""
    fields = envelope.get('fields') or {}
    words = [str(v) for v in fields.values() if v not in (None, '')] if isinstance(fields, dict) else []
    words += [str(envelope['original_name'])] if envelope.get('original_name') else []
    words += [str(t) for t in envelope.get('tags') or [] if isinstance(t, str)]
    return ' '.join(words) or None


def _apply(row: Any, values: Dict[str, Any]) -> bool:
    changed = False
    for key, value in values.items():
        if getattr(row, key) != value:
            setattr(row, key, value)
            changed = True
    return changed


def _find(session: Any, store: fmt.Disk, uuid: str, action: str,
          lock: bool = False) -> Tuple[Any, Dict[str, Any]]:
    """The Document row the user reaches by `uuid`, judged for `action`, and
    the envelope it points at, which must be the same document (see the module)."""
    _, Document = _models(kitebase.utils.get_app())
    query = session.query(Document).filter(Document.uuid == str(uuid))
    if lock:
        query = query.with_for_update()
    row = query.one_or_none()
    if row is None or not access.row_visible(session, Document, row.id):
        raise NotFound(f'No document {uuid}')
    access.check_row(session, Document, row.id, action)
    try:
        envelope = store.read(row.path)
    except (fmt.DiskError, OSError):
        envelope = None
    if (envelope is None or envelope.get('uuid') != row.uuid
            or not str(row.path).startswith(f'{row.container_id}/')):
        raise NotFound(f'Document {uuid} is not where the index says: run the reindex')
    return row, envelope


def _clean_meta(meta: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: v for k, v in (meta or {}).items() if k in EDITABLE and k != 'url'}
    if 'title' in out and (not isinstance(out['title'], str) or not out['title'].strip()):
        raise Invalid('A document needs a title')
    if 'tags' in out:
        out['tags'] = clean_tags(out['tags'])
    if 'type' in out or 'fields' in out:
        from dms import doctypes
        out['type'] = doctypes.check_type(out.get('type'))
        if out['type'] is None:
            out.pop('type')
        if 'fields' in out:
            out['fields'] = doctypes.clean_fields(out.get('type'), out['fields'])
            if not out['fields']:
                out.pop('fields')
    return out


# ── Tags ──────────────────────────────────────────────────────────────────────
#
# The envelope holds the tags as names, `[to-pay, Customers/Riverside]`; the
# tables hold the vocabulary and the links, aligned from the envelope after it
# is written. A tag is created by whoever writes a document that carries it:
# the vocabulary is the system's, and a tag nobody carries goes, unless the
# application proposes it.

def clean_tags(values: Any) -> List[str]:
    """The tags a client writes, as the envelope keeps them: cleaned, each once."""
    if values is None:
        return []
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise Invalid("'tags' is a list of names")
    out: Dict[str, str] = {}
    for value in values:
        if not value.strip():
            continue
        error = name_error(value)
        if error:
            raise Invalid(f'{value}: {error}')
        out.setdefault(name_key(value), clean_name(value))
    return list(out.values())


def _tag_ids(session: Any, names: List[str]) -> List[Any]:
    """The vocabulary rows of `names`, created when missing."""
    DocumentTag = kitebase.utils.get_app().models['DocumentTag']
    keys = {name_key(n): n for n in names}
    found = {t.name_key: t.id for t in session.query(DocumentTag).filter(
        DocumentTag.name_key.in_(list(keys)))} if keys else {}
    for key, name in keys.items():
        if key not in found:
            tag = DocumentTag(name=name)
            session.add(tag)
            session.flush()
            found[key] = tag.id
    return [found[key] for key in keys]


def _link_tags(session: Any, row: Any, names: List[str]) -> None:
    app = kitebase.utils.get_app()
    kitebase.refsets.write(app, session, app.tables['Document'], row,
                           {'tags': _tag_ids(session, names)})


def _prune_tags(session: Any) -> int:
    """Remove the tags no document carries and nobody proposes."""
    app = kitebase.utils.get_app()
    DocumentTag, Link = app.models['DocumentTag'], app.models['DocumentTagLink']
    unused = session.query(DocumentTag).filter(
        DocumentTag.proposed.is_(False), ~DocumentTag.id.in_(select(Link.tag_id))).all()
    for tag in unused:
        session.delete(tag)
    session.flush()
    return len(unused)


# ── Containers ────────────────────────────────────────────────────────────────
#
# A container is open, or reserved: to the users its manifest names
# (`readers`), or with `restricted: true` to the roles the installation names
# for it. The readers are names on disk, rows of ContainerReader in the index.

def _reader_ids(session: Any, names: List[str]) -> Tuple[List[Any], List[str]]:
    """The keys of the users named, and the names no user has."""
    User = kitebase.utils.get_app().models['User']
    found = {u.username: u.id for u in session.query(User).filter(User.username.in_(names))} if names else {}
    return [found[n] for n in names if n in found], [n for n in names if n not in found]


def _sync_readers(session: Any, row: Any, manifest: Dict[str, Any], ids: List[Any]) -> None:
    """The index of a container as its manifest says: readers and reservation.
    A reader named but unknown still reserves it: nobody gains a container
    because a name is misspelled."""
    Reader = kitebase.utils.get_app().models['ContainerReader']
    current = {r.user_id: r for r in session.query(Reader).filter(Reader.container_id == row.id)}
    for user_id, reader in current.items():
        if user_id not in ids:
            session.delete(reader)
    for user_id in ids:
        if user_id not in current:
            session.add(Reader(container_id=row.id, user_id=user_id))
    _apply(row, {'label': manifest['label'][:120],
                 'restricted': manifest['restricted'] or bool(manifest.get('readers')),
                 **field_columns('Container', manifest.get('marks'))})


def users() -> List[Dict[str, Any]]:
    """The users a container may be given to, as choices: active ones."""
    User = kitebase.utils.get_app().models['User']
    with access.system(), kitebase.utils.get_app().get_session() as session:
        query = session.query(User)
        if hasattr(User, 'is_active'):
            query = query.filter(User.is_active.is_(True))
        return [{'value': u.username, 'label': u.name or u.username}
                for u in query.order_by(User.username)]


def readers(code: str) -> Dict[str, Any]:
    """Who sees a container the caller sees: its readers as the manifest names them."""
    app = kitebase.utils.get_app()
    Container, _ = _models(app)
    with app.get_session() as session:
        if session.get(Container, code) is None or not access.row_visible(session, Container, code):
            raise NotFound(f'No container {code!r}')
    manifest = disk_of(app).read_manifest(code)
    return {'id': code, 'label': manifest['label'], 'readers': manifest['readers'],
            'restricted': manifest['restricted']}


def set_readers(code: str, names: Any) -> Dict[str, Any]:
    """Give a container to these users, or open it with none: the manifest
    first, then the index. Only a container the caller sees: who shares
    passes on what they reach, never more."""
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise Invalid("'readers' is a list of user names")
    names = list(dict.fromkeys(n for n in names if n))
    app = kitebase.utils.get_app()
    Container, _ = _models(app)
    store = disk_of(app)
    with app.get_session() as session:
        row = session.get(Container, code)
        if row is None or not access.row_visible(session, Container, code):
            raise NotFound(f'No container {code!r}')
        with access.system():
            ids, unknown = _reader_ids(session, names)
        if unknown:
            raise Invalid(_f('No user {names}', names=', '.join(unknown)))
        manifest = store.read_manifest(code)
        if not manifest['valid']:
            raise Invalid(_f('The manifest of {code} is not valid: the sysadmin repairs it',
                             code=code))
        store.write_manifest(code, manifest['label'], manifest['restricted'], names)
        _sync_readers(session, row, dict(manifest, readers=names), ids)
        session.commit()
        return {'id': code, 'label': row.label, 'readers': names, 'restricted': row.restricted}


def mark_container(code: str, key: str, value: Any) -> Dict[str, Any]:
    """Write a key of another plugin in the manifest of a container the caller sees, or
    take it away with None; then the columns that hold it."""
    app = kitebase.utils.get_app()
    Container, _ = _models(app)
    store = disk_of(app)
    with app.get_session() as session:
        row = session.get(Container, code)
        if row is None or not access.row_visible(session, Container, code):
            raise NotFound(f'No container {code!r}')
        manifest = store.read_manifest(code)
        if not manifest['valid']:
            raise Invalid(_f('The manifest of {code} is not valid: the sysadmin repairs it',
                             code=code))
        marks = {k: v for k, v in {**manifest['marks'], key: value}.items() if v is not None}
        store.write_manifest(code, manifest['label'], manifest['restricted'], manifest['readers'], marks)
        _apply(row, field_columns('Container', marks))
        session.commit()
        return {'id': code, 'label': row.label}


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

def _create(container: str, kind: str, title: str, write, judge: bool = True) -> Dict[str, Any]:
    """Add the row, judge it, write the disk, complete the row: see the module.
    `judge=False` is the system's own write (an inbound folder the sysadmin
    pointed at the container), never the user's."""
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
        if judge:
            access.check_row(session, Document, row.id, 'create')
        try:
            found = write(store, uuid)
        except fmt.DiskError as e:
            raise Invalid(str(e))
        _apply(row, row_values(store, found))
        _link_tags(session, row, found.envelope.get('tags') or [])
        session.commit()
        index_text(store, found.path, found.envelope)
        return describe(app, store, row, found.envelope)


def add_file(container: str, upload: Any, meta: Dict[str, Any],
             inbound: Optional[str] = None, judge: bool = True) -> Dict[str, Any]:
    """A file uploaded by the user, or collected from the inbound folder
    `inbound` by the system, which then writes it without the user's rules.
    `judge=False` is another write of the system: a file uploaded from a
    record into the container its table names (links.py)."""
    app = kitebase.utils.get_app()
    opts = options(app)
    meta = _clean_meta(meta)
    meta['original_name'] = upload.filename.replace('\\', '/').rsplit('/', 1)[-1]
    if inbound:
        meta['inbound'] = inbound
    name = media.sanitize_name(upload.filename)
    chunks = media.checked_upload('file', opts['accept'], upload)
    title = meta.get('title') or meta['original_name']
    meta['title'] = title
    return _create(container, 'file', title, lambda store, uuid: store.add_file(
        container, name, chunks, meta, apptime.today(), opts['max_size'], uuid),
        judge=judge and not inbound)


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
        'path': row.path, 'mime': row.mime, 'size': row.size, 'format': row.format,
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
        row, envelope = _find(session, store, uuid, 'read')
        try:
            body = store.read_body(row.path) if row.kind == 'note' else None
        except (fmt.DiskError, OSError) as e:
            raise NotFound(f'Document {uuid} is not on disk ({e}): run the reindex')
        return describe(app, store, row, envelope, body)


def update(uuid: str, changes: Dict[str, Any], expect: Optional[str] = None) -> Dict[str, Any]:
    """Change the envelope, then the row. `expect` is the digest read before."""
    changes = {k: v for k, v in (changes or {}).items() if k in EDITABLE}
    if 'title' in changes:
        _clean_meta({'title': changes['title']})
    if 'tags' in changes:
        changes['tags'] = clean_tags(changes['tags']) or None
    app = kitebase.utils.get_app()
    store = disk_of(app)
    with _locked(uuid), app.get_session() as session:
        row, current = _find(session, store, uuid, 'update', lock=True)
        if 'type' in changes or 'fields' in changes:
            from dms import doctypes
            if 'type' in changes:
                changes['type'] = doctypes.check_type(changes['type'], current.get('type'))
            if 'fields' in changes:
                kind_of = changes['type'] if 'type' in changes else current.get('type')
                changes['fields'] = doctypes.clean_fields(kind_of, changes['fields']) or None
        try:
            envelope = store.update(row.path, changes, expect)
        except fmt.Conflict as e:
            raise Conflict(str(e))
        except (fmt.DiskError, ValueError) as e:
            raise Invalid(str(e))
        _apply(row, row_values(store, fmt.Found(row.path, envelope)))
        if 'tags' in changes:
            _link_tags(session, row, envelope.get('tags') or [])
            _prune_tags(session)
        session.commit()
        return describe(app, store, row, envelope)


def write_body(uuid: str, body: str, expect: Optional[str] = None) -> Dict[str, Any]:
    if not isinstance(body, str):
        raise Invalid('The body of a note is text')
    app = kitebase.utils.get_app()
    store = disk_of(app)
    with _locked(uuid), app.get_session() as session:
        row, _ = _find(session, store, uuid, 'update', lock=True)
        try:
            envelope = store.write_body(row.path, body, expect)
        except fmt.Conflict as e:
            raise Conflict(str(e))
        except fmt.DiskError as e:
            raise Invalid(str(e))
        _apply(row, row_values(store, fmt.Found(row.path, envelope)))
        session.commit()
        index_text(store, row.path, envelope)
        return describe(app, store, row, envelope, body)


# ── Text files, written in place ──────────────────────────────────────────────
#
# A text file is edited as text and written back as the bytes it was: the
# same encoding and the same line endings, since the program that reads it
# again (a spreadsheet for a csv) expects them.

TEXT_FORMATS = ('txt', 'csv', 'md', 'json', 'xml', 'log', 'yaml', 'yml')

# The largest text file the editor opens: beyond it the file is downloaded
TEXT_MAX = 2_000_000


def is_text(row: Any) -> bool:
    return row.kind == 'file' and row.format in TEXT_FORMATS


def _decoded(data: bytes) -> Tuple[str, str, str]:
    """The text of a file with its encoding and line ending: UTF-8 (with its
    mark when it has one) when it is, the Windows encoding otherwise."""
    newline = '\r\n' if b'\r\n' in data else '\n'
    for encoding in ('utf-8-sig' if data.startswith(b'\xef\xbb\xbf') else 'utf-8', 'cp1252'):
        try:
            return data.decode(encoding).replace('\r\n', '\n'), encoding, newline
        except UnicodeDecodeError:
            continue
    return data.decode('cp1252', errors='replace').replace('\r\n', '\n'), 'cp1252', newline


def _text_file(session: Any, store: fmt.Disk, uuid: str, action: str,
               lock: bool = False) -> Tuple[Any, Dict[str, Any], bytes]:
    row, envelope = _find(session, store, uuid, action, lock=lock)
    if not is_text(row):
        raise Invalid(_f('{title} is not a text file', title=row.title))
    data = (store.root / row.path).read_bytes()
    if len(data) > TEXT_MAX:
        raise Invalid(_f('{title} is too large to edit here: download it', title=row.title))
    return row, envelope, data


def _text_answer(app: Any, row: Any, envelope: Dict[str, Any], data: bytes) -> Dict[str, Any]:
    body, encoding, _ = _decoded(data)
    return {'uuid': row.uuid, 'title': row.title, 'format': row.format, 'body': body,
            'encoding': encoding, 'digest': fmt.digest(envelope),
            'url': app.media.url(f'{ROOT}:{row.path}')}


def read_text(uuid: str) -> Dict[str, Any]:
    app = kitebase.utils.get_app()
    store = disk_of(app)
    with app.get_session() as session:
        row, envelope, data = _text_file(session, store, uuid, 'read')
        return _text_answer(app, row, envelope, data)


def write_text(uuid: str, body: Any, expect: Optional[str] = None) -> Dict[str, Any]:
    """Write a text file back, in its encoding and with its line endings.
    `expect` is the digest read: a file changed meanwhile is refused."""
    if not isinstance(body, str):
        raise Invalid('The text of a file is text')
    app = kitebase.utils.get_app()
    store = disk_of(app)
    with _locked(uuid), app.get_session() as session:
        row, _, data = _text_file(session, store, uuid, 'update', lock=True)
        _, encoding, newline = _decoded(data)
        try:
            new = body.replace('\r\n', '\n').replace('\n', newline).encode(encoding)
        except UnicodeEncodeError as e:
            raise Invalid(_f("'{char}' cannot be written in this file, whose encoding is {encoding}",
                             char=e.object[e.start:e.end], encoding=encoding))
        if len(new) > options(app)['max_size']:
            raise Invalid(_('The text is larger than a document may be'))
        try:
            envelope = store.write_content(row.path, new, expect)
        except fmt.Conflict as e:
            raise Conflict(str(e))
        except fmt.DiskError as e:
            raise Invalid(str(e))
        _apply(row, row_values(store, fmt.Found(row.path, envelope)))
        session.commit()
        index_text(store, row.path, envelope)
        return _text_answer(app, row, envelope, new)


def move(uuid: str, container: str) -> Dict[str, Any]:
    """Move to another container: the row may change there (update) and the
    document may be created there (create), both judged before the disk moves."""
    app = kitebase.utils.get_app()
    Container, Document = _models(app)
    store = disk_of(app)
    with _locked(uuid), app.get_session() as session:
        row, envelope = _find(session, store, uuid, 'update', lock=True)
        if row.container_id == container:
            return describe(app, store, row, envelope)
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
        row, _ = _find(session, store, uuid, 'delete', lock=True)
        try:
            where = store.trash(row.path)
        except fmt.DiskError as e:
            raise Invalid(str(e))
        _link_tags(session, row, [])
        session.delete(row)
        _prune_tags(session)
        session.commit()
        _forget_text({uuid})
        return {'uuid': uuid, 'trash': where}


# ── The text inside the documents ─────────────────────────────────────────────

def text_index() -> TextIndex:
    """The index of the words, where the application runs: relative paths in
    config.yaml are read from there too."""
    return TextIndex(Path(TEXT_INDEX).resolve())


def _stamp(envelope: Dict[str, Any]) -> Optional[str]:
    """What the text was read from: a changed content or a better reader
    reads it again. None for what has no content, a link."""
    digest = envelope.get('sha256')
    return f"{digest}:{extract.VERSION}" if digest and envelope.get('kind') != 'link' else None


def index_text(store: fmt.Disk, path: str, envelope: Dict[str, Any],
               index: Optional[TextIndex] = None, known: Optional[str] = None) -> bool:
    """Read the text of a document into the index, unless `known` says it is
    there already. A derived thing: a failure is logged, never raised, and the
    reindex tries again. True when the text was read."""
    stamp = _stamp(envelope)
    if stamp is None or stamp == known:
        return False
    try:
        if envelope['kind'] == 'note':
            text = extract.clean(store.read_body(path))
        else:
            text = extract.text_of(store.root / path, envelope.get('original_name'))
        if text is None:
            return False
        (index or text_index()).put(envelope['uuid'], stamp, text)
        return True
    except Exception:
        log.exception('dms: the text of %s was not indexed', path)
        return False


def _forget_text(uuids: Set[str]) -> None:
    try:
        text_index().drop(uuids)
    except Exception:
        log.exception('dms: the text index was not updated')


def find_in_text(text: str) -> Optional[List[Any]]:
    """The search source of Document: the rows whose text holds every word
    typed. The index knows uuids; the query that uses these ids still applies
    the user's record rules."""
    uuids = text_index().match(text)
    if not uuids:
        return None
    app = kitebase.utils.get_app()
    _, Document = _models(app)
    with access.system(), app.get_session() as session:
        return list(session.scalars(select(Document.id).where(Document.uuid.in_(uuids))))


register_search_source('Document', find_in_text)


def _reindex_text(store: fmt.Disk, documents: List[fmt.Found],
                  problems: List[Dict[str, Any]]) -> int:
    """Align the index of the words with the disk: what changed is read
    again, what is gone is dropped. The count of the documents read."""
    index = text_index()
    known = index.stamps()
    read = 0
    for item in documents:
        read += index_text(store, item.path, item.envelope, index,
                           known.get(item.envelope['uuid']))
    index.drop(set(known) - {item.envelope['uuid'] for item in documents})
    for reader in extract.readers_missing():
        problems.append({'path': TEXT_INDEX, 'code': 'reader_missing',
                         'detail': _f('{reader} is not installed: the text of these '
                                      'documents is not searched', reader=reader)})
    return read


# ── The rebuild ───────────────────────────────────────────────────────────────

def _envelope_tags(item: fmt.Found, problems: List[Dict[str, Any]]) -> List[str]:
    """The tags of an envelope read from disk: a name that cannot be a tag is
    reported and left out, the envelope untouched."""
    values = item.envelope.get('tags') or []
    if not isinstance(values, list):
        problems.append({'path': item.path, 'code': 'invalid_tags',
                         'detail': _f('tags is not a list')})
        return []
    names = []
    for value in values:
        error = name_error(value) if isinstance(value, str) else _f('not a name')
        if error:
            problems.append({'path': item.path, 'code': 'invalid_tag',
                             'detail': f'{value!r}: {error}'})
        else:
            names.append(value)
    return names


def _propose(session: Any, names: List[Any], problems: List[Dict[str, Any]]) -> None:
    """The proposed tags are the ones `dms: proposed_tags` lists, no others."""
    DocumentTag = kitebase.utils.get_app().models['DocumentTag']
    valid = []
    for name in names:
        error = name_error(name) if isinstance(name, str) else _f('not a name')
        if error:
            problems.append({'path': 'config.yaml', 'code': 'invalid_tag',
                             'detail': f'dms.proposed_tags {name!r}: {error}'})
        else:
            valid.append(name)
    wanted = set(_tag_ids(session, valid))
    for tag in session.query(DocumentTag):
        tag.proposed = tag.id in wanted
    session.flush()

def reindex(verify: bool = True) -> Dict[str, Any]:
    """Align the tables with the disk: rows added, changed and removed by uuid,
    never emptied and reloaded. What does not add up is reported, not repaired."""
    app = kitebase.utils.get_app()
    Container, Document = _models(app)
    store = disk_of(app)
    scan = store.scan(verify=verify)
    problems = [{'path': p.path, 'code': p.code, 'detail': p.detail} for p in scan.problems]
    counts = {'added': 0, 'updated': 0, 'removed': 0}
    with access.system(), app.get_session() as session:
        rows = {c.id: c for c in session.query(Container)}
        for code, manifest in scan.containers.items():
            row = rows.get(code)
            if row is None:
                row = Container(id=code, label=manifest['label'][:120], restricted=True)
                session.add(row)
                session.flush()
            ids, unknown = _reader_ids(session, manifest['readers'])
            for name in unknown:
                problems.append({'path': code, 'code': 'unknown_reader',
                                 'detail': _f('no user {name}: the container stays reserved',
                                              name=name)})
            _sync_readers(session, row, manifest, ids)
        session.flush()

        _propose(session, options(app)['proposed_tags'], problems)
        from dms import doctypes
        filled = doctypes.fill(session, problems)
        docs = {d.uuid: d for d in session.query(Document)}
        found = set()
        for item in scan.documents:
            found.add(item.envelope['uuid'])
            values = row_values(store, item)
            row = docs.get(values['uuid'])
            if row is None:
                row = Document(**values)
                session.add(row)
                session.flush()
                counts['added'] += 1
            elif _apply(row, values):
                counts['updated'] += 1
            _link_tags(session, row, _envelope_tags(item, problems))
        for uuid, row in docs.items():
            if uuid not in found:
                _link_tags(session, row, [])
                session.delete(row)
                counts['removed'] += 1
        session.flush()
        _prune_tags(session)

        from dms import links
        links.check(session, found, problems)

        for code, row in rows.items():
            if code not in scan.containers and not session.query(Document).filter(
                    Document.container_id == code).first():
                session.delete(row)
        session.commit()
    if filled:
        doctypes.write_catalog()
    counts['texts'] = _reindex_text(store, scan.documents, problems)
    message = _f('{documents} documents in {containers} containers: {added} added, '
                 '{updated} changed, {removed} removed, {texts} texts read.',
                 documents=len(scan.documents), containers=len(scan.containers), **counts)
    if problems:
        shown = '\n'.join(f"{p['path']}: {p['detail']}" for p in problems[:20])
        more = len(problems) - 20
        message += '\n' + _f('To look at ({count}):', count=len(problems)) + '\n' + shown
        if more > 0:
            message += '\n' + _f('and {count} more', count=more)
    return {**counts, 'containers': len(scan.containers), 'documents': len(scan.documents),
            'problems': problems, 'message': message}

