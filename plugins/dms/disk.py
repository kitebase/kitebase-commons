"""The DMS on disk: envelopes, placement, the writes and the scan.

This module imports nothing of kitebase, and a test checks it: the format is
the part that cannot be corrected later, and it must stay readable and
testable on its own. The disk is the source; the tables are rebuilt from what
`Disk.scan()` reads.

Layout under the dms root, one folder per container:

    <container>/.container.yaml               label, restricted, readers
    <container>/yyyy/mm/name.pdf              a file ...
    <container>/yyyy/mm/name.pdf.meta.yaml    ... and its envelope
    <container>/yyyy/mm/name.md               a note: the envelope is its front matter
    <container>/yyyy/mm/name.meta.yaml        a link: the envelope alone
    <container>/.trash/<uuid>/                deleted documents

A document's `path` is relative to the root: the content file for a file or
a note, the envelope's name without `.meta.yaml` for a link. The container is
its first segment. Names starting with a dot are never content.

Names come in already sanitized (kitebase.media.sanitize_name): here they are
only checked to be a single safe segment. Every write goes to a temporary file
and is renamed over the target, so a reader never sees half an envelope.
"""
import datetime
import hashlib
import os
import re
import tempfile
import uuid as uuidlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

import yaml

ENVELOPE = '.meta.yaml'
MANIFEST = '.container.yaml'
TRASH = '.trash'
KINDS = ('file', 'note', 'link')
LINK_SCHEMES = ('http://', 'https://', 'mailto:')

# The keys only the system writes: an update never changes them.
SYSTEM_KEYS = frozenset({'uuid', 'kind', 'original_name', 'inbound', 'sha256', 'version',
                         'versions'})
# The order an envelope is written in; unknown keys follow, as they were.
KEY_ORDER = ('uuid', 'kind', 'title', 'url', 'original_name', 'inbound', 'sha256', 'version',
             'type', 'tags', 'fields', 'versions')

_MANIFEST_KEYS = ('label', 'restricted', 'readers')
_CONTAINER_CODE = re.compile(r'^[a-z0-9][a-z0-9_-]{0,31}$')
_CHUNK = 1 << 16


class DiskError(Exception):
    """A request the format refuses: a bad name, a missing document."""


class Conflict(DiskError):
    """The envelope changed since the caller read it."""


@dataclass
class Found:
    """A document the scan read: where it is and what its envelope says."""
    path: str
    envelope: Dict[str, Any]

    @property
    def container(self) -> str:
        return self.path.split('/', 1)[0]


@dataclass
class Problem:
    """Something on disk that does not add up. The scan reports, never repairs.

    `code` is one of: invalid_envelope, missing_content, naked_file,
    naked_note, modified, duplicate_uuid, no_manifest.
    """
    path: str
    code: str
    detail: str = ''


@dataclass
class Scan:
    containers: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    documents: List[Found] = field(default_factory=list)
    problems: List[Problem] = field(default_factory=list)


# ── Envelopes ─────────────────────────────────────────────────────────────────

def new_uuid() -> str:
    return str(uuidlib.uuid4())


def _ordered(envelope: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: envelope[k] for k in KEY_ORDER if envelope.get(k) not in (None, [], {})}
    out.update((k, v) for k, v in envelope.items() if k not in KEY_ORDER and v is not None)
    return out


def dump_envelope(envelope: Dict[str, Any]) -> str:
    return yaml.safe_dump(_ordered(envelope), sort_keys=False, allow_unicode=True,
                          default_flow_style=None, width=100)


def digest(envelope: Dict[str, Any]) -> str:
    """A fingerprint of an envelope, which a form sends back to say what it read."""
    return hashlib.sha256(dump_envelope(envelope).encode('utf-8')).hexdigest()[:16]


def _load_mapping(text: str) -> Dict[str, Any]:
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise ValueError('not a mapping')
    return data


def split_note(text: str) -> Tuple[Optional[Dict[str, Any]], str]:
    """The front matter of a note and its body; None when it has no front matter."""
    if not text.startswith('---\n'):
        return None, text
    end = text.find('\n---\n', 3)
    if end < 0:
        return None, text
    return _load_mapping(text[4:end + 1]), text[end + 5:]


def join_note(envelope: Dict[str, Any], body: str) -> str:
    return f'---\n{dump_envelope(envelope)}---\n{body}'


def _check_envelope(envelope: Dict[str, Any]) -> None:
    if not isinstance(envelope.get('uuid'), str) or not envelope['uuid']:
        raise ValueError('no uuid')
    if envelope.get('kind') not in KINDS:
        raise ValueError(f"kind {envelope.get('kind')!r}")
    tags = envelope.get('tags', [])
    if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        raise ValueError('tags is not a list of names')
    if not isinstance(envelope.get('fields', {}), dict):
        raise ValueError('fields is not a mapping')


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(_CHUNK), b''):
            h.update(chunk)
    return h.hexdigest()


def _body_hash(body: str) -> str:
    return _sha256_bytes(body.encode('utf-8'))


# ── Low-level writes ──────────────────────────────────────────────────────────

def _atomic_write(path: Path, data: bytes) -> None:
    """Write `data` at `path` through a temporary file renamed over it."""
    fd, tmp = tempfile.mkstemp(prefix='.', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _split_ext(name: str) -> Tuple[str, str]:
    stem, dot, ext = name.rpartition('.')
    return (stem, '.' + ext) if dot and stem else (name, '')


def _claim(folder: Path, name: str, taken, tail: str = '') -> Tuple[Path, int]:
    """Create `name` + `tail` in `folder` exclusively, with a suffix on `name`
    if it is taken: a link claims `site-1.meta.yaml`, never `site.meta-1.yaml`.

    `taken(candidate)` says whether a name is busy for another reason (the
    envelope of a file of that name). Returns the path and its open fd.
    """
    folder.mkdir(parents=True, exist_ok=True)
    stem, ext = _split_ext(name)
    for n in range(10000):
        candidate = folder / ((name if n == 0 else f'{stem}-{n}{ext}') + tail)
        if taken(candidate):
            continue
        try:
            return candidate, os.open(candidate, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        except FileExistsError:
            continue
    raise DiskError(f'No free name for {name!r} in {folder}')


def _check_name(name: str) -> str:
    if (not name or name.startswith('.') or '/' in name or '\\' in name or '\x00' in name
            or name.endswith(ENVELOPE)):
        raise DiskError(f'Not a document name: {name!r}')
    return name


# ── The store ─────────────────────────────────────────────────────────────────

class Disk:
    """The dms root: containers, documents and the scan that reads them back."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()

    # Paths

    def _abs(self, path: str) -> Path:
        parts = path.split('/')
        if len(parts) < 2 or any(p in ('', '.', '..') or p.startswith('.') for p in parts):
            raise DiskError(f'Not a document path: {path!r}')
        target = (self.root / path).resolve()
        if self.root not in target.parents:
            raise DiskError(f'Document path leaves the root: {path!r}')
        return target

    def _rel(self, target: Path) -> str:
        return target.relative_to(self.root).as_posix()

    def container_dir(self, code: str) -> Path:
        if not _CONTAINER_CODE.match(code or ''):
            raise DiskError(f'Not a container code: {code!r}')
        return self.root / code

    @staticmethod
    def _envelope_file(target: Path, kind: str) -> Path:
        if kind == 'note':
            return target
        return target.with_name(target.name + ENVELOPE)

    def _kind_of(self, target: Path) -> str:
        if target.suffix == '.md' and target.is_file() and not target.with_name(target.name + ENVELOPE).exists():
            return 'note'
        envelope = target.with_name(target.name + ENVELOPE)
        if envelope.is_file():
            return 'file' if target.exists() else 'link'
        raise DiskError(f'No document at {self._rel(target)!r}')

    # Containers

    def read_manifest(self, code: str) -> Dict[str, Any]:
        """The manifest of a container. Missing or invalid, it is restricted.

        `readers` names the users who see the container: a container with
        readers is theirs. `restricted: true` reserves it with no readers, to
        the roles the installation names for it. `marks` are the keys that are
        not of this plugin, as another wrote them.
        """
        path = self.container_dir(code) / MANIFEST
        try:
            data = _load_mapping(path.read_text(encoding='utf-8'))
            restricted = data.get('restricted', False)
            if not isinstance(restricted, bool):
                raise ValueError('restricted is not true or false')
            readers = data.get('readers') or []
            if not isinstance(readers, list) or not all(isinstance(r, str) and r for r in readers):
                raise ValueError('readers is not a list of user names')
            return {'label': str(data.get('label') or code), 'restricted': restricted,
                    'readers': list(dict.fromkeys(readers)), 'valid': True,
                    'marks': {k: v for k, v in data.items() if k not in _MANIFEST_KEYS}}
        except (OSError, ValueError, yaml.YAMLError):
            return {'label': code, 'restricted': True, 'readers': [], 'valid': False,
                    'marks': {}}

    def create_container(self, code: str, label: str, restricted: bool = False) -> None:
        folder = self.container_dir(code)
        try:
            folder.mkdir(parents=True)
        except FileExistsError:
            raise DiskError(f'Container {code!r} exists')
        self.write_manifest(code, label, restricted)

    def write_manifest(self, code: str, label: str, restricted: bool,
                       readers: Optional[List[str]] = None,
                       marks: Optional[Dict[str, Any]] = None) -> None:
        """Write the manifest of a container; its marks stay, unless they are given."""
        data: Dict[str, Any] = {'label': label, 'restricted': bool(restricted)}
        if readers:
            data['readers'] = list(dict.fromkeys(readers))
        data.update(self.read_manifest(code)['marks'] if marks is None else marks)
        text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
        _atomic_write(self.container_dir(code) / MANIFEST, text.encode('utf-8'))

    def containers(self) -> List[str]:
        if not self.root.is_dir():
            return []
        return sorted(p.name for p in self.root.iterdir()
                      if p.is_dir() and _CONTAINER_CODE.match(p.name))

    def _month_dir(self, container: str, today: datetime.date) -> Path:
        folder = self.container_dir(container)
        if not folder.is_dir():
            raise DiskError(f'No container {container!r}')
        return folder / f'{today:%Y}' / f'{today:%m}'

    # Creation

    @staticmethod
    def _new_envelope(kind: str, meta: Dict[str, Any], uuid: Optional[str]) -> Dict[str, Any]:
        envelope = {k: v for k, v in meta.items() if k not in SYSTEM_KEYS}
        envelope.update(uuid=uuid or new_uuid(), kind=kind)
        _check_envelope(envelope)
        return envelope

    def add_file(self, container: str, name: str, chunks: Iterable[bytes],
                 meta: Dict[str, Any], today: datetime.date,
                 max_size: Optional[int] = None, uuid: Optional[str] = None) -> Found:
        """Store a new file and its envelope. `meta` is title, type, tags, fields;
        `original_name`, the name the file came with, and `inbound`, the inbound
        folder it was collected from, are kept when given. `uuid` is the
        identity the caller already chose, a new one when not given."""
        envelope = self._new_envelope('file', meta, uuid)
        for key in ('original_name', 'inbound'):
            if meta.get(key):
                envelope[key] = str(meta[key])
        folder = self._month_dir(container, today)
        target, fd = _claim(folder, _check_name(name),
                            lambda c: c.with_name(c.name + ENVELOPE).exists())
        h, written = hashlib.sha256(), 0
        try:
            with os.fdopen(fd, 'wb') as f:
                for chunk in chunks:
                    written += len(chunk)
                    if max_size is not None and written > max_size:
                        raise DiskError(f'File larger than {max_size} bytes')
                    h.update(chunk)
                    f.write(chunk)
            envelope['sha256'] = h.hexdigest()
            envelope.setdefault('title', _split_ext(target.name)[0])
            _atomic_write(self._envelope_file(target, 'file'), dump_envelope(envelope).encode('utf-8'))
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        return Found(self._rel(target), envelope)

    def add_note(self, container: str, name: str, body: str,
                 meta: Dict[str, Any], today: datetime.date, uuid: Optional[str] = None) -> Found:
        envelope = self._new_envelope('note', meta, uuid)
        envelope['sha256'] = _body_hash(body)
        stem = _split_ext(_check_name(name))[0] if name.endswith('.md') else _check_name(name)
        folder = self._month_dir(container, today)
        target, fd = _claim(folder, stem + '.md', lambda c: c.with_name(c.name + ENVELOPE).exists())
        os.close(fd)
        try:
            _atomic_write(target, join_note(envelope, body).encode('utf-8'))
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        return Found(self._rel(target), envelope)

    def add_link(self, container: str, name: str, url: str,
                 meta: Dict[str, Any], today: datetime.date, uuid: Optional[str] = None) -> Found:
        if not isinstance(url, str) or not url.lower().startswith(LINK_SCHEMES):
            raise DiskError(f'Only http, https and mailto links: {url!r}')
        envelope = self._new_envelope('link', meta, uuid)
        envelope['url'] = url
        folder = self._month_dir(container, today)
        claimed, fd = _claim(folder, _check_name(name),
                             lambda c: c.with_name(c.name[:-len(ENVELOPE)]).exists(), ENVELOPE)
        os.close(fd)
        try:
            _atomic_write(claimed, dump_envelope(envelope).encode('utf-8'))
        except BaseException:
            claimed.unlink(missing_ok=True)
            raise
        return Found(self._rel(claimed)[:-len(ENVELOPE)], envelope)

    # Reading

    def read(self, path: str) -> Dict[str, Any]:
        """The envelope of the document at `path`."""
        return self._read(self._abs(path))[0]

    def read_body(self, path: str) -> str:
        target = self._abs(path)
        if self._kind_of(target) != 'note':
            raise DiskError(f'Not a note: {path!r}')
        return self._read(target)[1]

    def _read(self, target: Path) -> Tuple[Dict[str, Any], str]:
        kind = self._kind_of(target)
        if kind == 'note':
            envelope, body = split_note(target.read_text(encoding='utf-8'))
            if envelope is None:
                raise DiskError(f'Note without front matter: {self._rel(target)!r}')
        else:
            envelope, body = _load_mapping(self._envelope_file(target, kind).read_text(encoding='utf-8')), ''
        _check_envelope(envelope)
        return envelope, body

    # Changes

    def update(self, path: str, changes: Dict[str, Any], expect: Optional[str] = None) -> Dict[str, Any]:
        """Change the envelope: a key set to None goes away, the system keys stay.

        `expect` is the digest of the envelope the caller read; if the envelope
        changed since, nothing is written and Conflict is raised.
        """
        target = self._abs(path)
        envelope, body = self._read(target)
        if expect is not None and digest(envelope) != expect:
            raise Conflict(f'The envelope of {path!r} changed since it was read')
        for key, value in changes.items():
            if key in SYSTEM_KEYS:
                continue
            if key == 'url' and envelope['kind'] != 'link':
                continue
            if value is None:
                envelope.pop(key, None)
            else:
                envelope[key] = value
        if envelope['kind'] == 'link' and not str(envelope.get('url', '')).lower().startswith(LINK_SCHEMES):
            raise DiskError(f"Only http, https and mailto links: {envelope.get('url')!r}")
        _check_envelope(envelope)
        self._write(target, envelope, body)
        return envelope

    def write_body(self, path: str, body: str, expect: Optional[str] = None) -> Dict[str, Any]:
        """Replace the body of a note; its hash follows."""
        target = self._abs(path)
        envelope, _ = self._read(target)
        if envelope['kind'] != 'note':
            raise DiskError(f'Not a note: {path!r}')
        if expect is not None and digest(envelope) != expect:
            raise Conflict(f'The envelope of {path!r} changed since it was read')
        envelope['sha256'] = _body_hash(body)
        self._write(target, envelope, body)
        return envelope

    def write_content(self, path: str, data: bytes, expect: Optional[str] = None) -> Dict[str, Any]:
        """Replace the content of a file, then its envelope with the new hash:
        what the editor of a text file writes. A crash between the two leaves
        a content the envelope's hash does not match, which the reindex
        reports."""
        target = self._abs(path)
        envelope, _ = self._read(target)
        if envelope['kind'] != 'file':
            raise DiskError(f'Not a file: {path!r}')
        if expect is not None and digest(envelope) != expect:
            raise Conflict(f'The envelope of {path!r} changed since it was read')
        _atomic_write(target, data)
        envelope['sha256'] = _sha256_bytes(data)
        self._write(target, envelope, '')
        return envelope

    def _write(self, target: Path, envelope: Dict[str, Any], body: str) -> None:
        if envelope['kind'] == 'note':
            _atomic_write(target, join_note(envelope, body).encode('utf-8'))
        else:
            _atomic_write(self._envelope_file(target, envelope['kind']),
                          dump_envelope(envelope).encode('utf-8'))

    def _members(self, target: Path, kind: str) -> List[Path]:
        """The files that make a document on disk."""
        if kind == 'note':
            return [target]
        if kind == 'link':
            return [self._envelope_file(target, kind)]
        return [target, self._envelope_file(target, kind)]

    def move(self, path: str, container: str) -> str:
        """Move a document to another container, same year and month. The new
        path may carry a suffix if the name is taken there."""
        target = self._abs(path)
        envelope, _ = self._read(target)
        kind = envelope['kind']
        rel_in_container = target.relative_to(self.root / path.split('/', 1)[0])
        if not self.container_dir(container).is_dir():
            raise DiskError(f'No container {container!r}')
        if container == path.split('/', 1)[0]:
            return path
        folder = self.container_dir(container) / rel_in_container.parent
        if kind == 'link':
            claimed, fd = _claim(folder, target.name,
                                 lambda c: c.with_name(c.name[:-len(ENVELOPE)]).exists(), ENVELOPE)
            os.close(fd)
            os.replace(self._envelope_file(target, kind), claimed)
            return self._rel(claimed)[:-len(ENVELOPE)]
        claimed, fd = _claim(folder, target.name, lambda c: c.with_name(c.name + ENVELOPE).exists())
        os.close(fd)
        os.replace(target, claimed)
        if kind == 'file':
            os.replace(self._envelope_file(target, kind), self._envelope_file(claimed, kind))
        return self._rel(claimed)

    def trash(self, path: str) -> str:
        """Move a document into its container's .trash/<uuid>/. Returns where."""
        target = self._abs(path)
        envelope, _ = self._read(target)
        bin_dir = self.root / path.split('/', 1)[0] / TRASH / envelope['uuid']
        bin_dir.mkdir(parents=True, exist_ok=True)
        for member in self._members(target, envelope['kind']):
            os.replace(member, bin_dir / member.name)
        return self._rel(bin_dir)

    # The scan

    def scan(self, verify: bool = True) -> Scan:
        """Read every container back. `verify` compares the hashes with the
        content, which reads every file."""
        result = Scan()
        seen: Dict[str, str] = {}
        for code in self.containers():
            manifest = self.read_manifest(code)
            result.containers[code] = manifest
            if not manifest['valid']:
                result.problems.append(Problem(code, 'no_manifest', 'treated as restricted'))
            for found in self._walk(self.root / code, result.problems, verify):
                other = seen.get(found.envelope['uuid'])
                if other is not None:
                    result.problems.append(Problem(found.path, 'duplicate_uuid', other))
                    continue
                seen[found.envelope['uuid']] = found.path
                result.documents.append(found)
        return result

    def _walk(self, folder: Path, problems: List[Problem], verify: bool) -> Iterator[Found]:
        for dirpath, dirnames, filenames in os.walk(folder):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith('.'))
            here = Path(dirpath)
            names = set(filenames)
            for name in sorted(names):
                if name.startswith('.'):
                    continue
                target = here / name
                rel = self._rel(target)
                if name.endswith(ENVELOPE):
                    found = self._from_envelope(target, names, problems, verify)
                    if found:
                        yield found
                elif name + ENVELOPE in names:
                    continue    # read through its envelope
                elif name.endswith('.md'):
                    found = self._from_note(target, problems, verify)
                    if found:
                        yield found
                else:
                    problems.append(Problem(rel, 'naked_file', 'a file with no envelope'))

    def _from_envelope(self, path: Path, names: set, problems: List[Problem],
                       verify: bool) -> Optional[Found]:
        content = path.name[:-len(ENVELOPE)]
        rel = self._rel(path.with_name(content))
        try:
            envelope = _load_mapping(path.read_text(encoding='utf-8'))
            _check_envelope(envelope)
        except (OSError, ValueError, yaml.YAMLError) as e:
            problems.append(Problem(self._rel(path), 'invalid_envelope', str(e)))
            return None
        if envelope['kind'] == 'file':
            if content not in names:
                problems.append(Problem(rel, 'missing_content', 'the envelope of a file with no file'))
                return None
            if verify and envelope.get('sha256') != _sha256_file(path.with_name(content)):
                problems.append(Problem(rel, 'modified', 'the file differs from its envelope'))
        elif envelope['kind'] == 'note':
            problems.append(Problem(self._rel(path), 'invalid_envelope', 'a note keeps its envelope in its front matter'))
            return None
        return Found(rel, envelope)

    def _from_note(self, path: Path, problems: List[Problem], verify: bool) -> Optional[Found]:
        rel = self._rel(path)
        try:
            envelope, body = split_note(path.read_text(encoding='utf-8'))
            if envelope is None:
                problems.append(Problem(rel, 'naked_note', 'a note with no front matter'))
                return None
            _check_envelope(envelope)
            if envelope['kind'] != 'note':
                raise ValueError(f"kind {envelope['kind']!r} in a note")
        except (OSError, ValueError, UnicodeDecodeError, yaml.YAMLError) as e:
            problems.append(Problem(rel, 'invalid_envelope', str(e)))
            return None
        if verify and envelope.get('sha256') != _body_hash(body):
            problems.append(Problem(rel, 'modified', 'the body differs from its envelope'))
        return Found(rel, envelope)
