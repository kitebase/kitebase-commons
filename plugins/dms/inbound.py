"""The inbound folders: where files arrive from outside, to be collected.

A folder the sysadmin declares, a media root of type fs: the share a scanner
saves to, the target of an SFTP upload, a synchronized folder. Each names the
container its files go to, and may give them a type and tags:

    dms:
      inbound:
        scans:    { root: scans, container: general }
        invoices: { root: invoices, container: accounts, type: invoice, tags: [to-pay] }
      inbound_settle: 60      # seconds a file must stay unchanged

Collecting reads the top level of each folder. A file is taken only when it
has not changed for `inbound_settle` seconds, since a scanner or a network
copy writes slowly; hidden files and temporary names are left alone. A file
becomes a document of its container, with the checks of an upload and the
name of its folder in the envelope (`inbound`), and leaves the folder only
once the document is committed. One that cannot, or that is already in the
container (the same content), goes to `.rejected/` with a file saying why: a
folder is never emptied in silence and never blocked.

The write is the system's: the sysadmin chose the container, so the rules of
whoever starts the collection do not judge it. Starting it asks `dms.collect`.
"""
import hashlib
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import kitebase.utils
from kitebase import access, media
from kitebase.errors import Invalid, Refusal
from kitebase.i18n import _, _f
from kitebase.media import UploadedFile

from dms import store

REJECTED = '.rejected'
# Names a program writes while it is still at work
_TEMPORARY = re.compile(r'(^~|\.(tmp|temp|part|partial|crdownload|download|swp)$)', re.I)
_CHUNK = 1 << 16


def folders() -> List[Dict[str, Any]]:
    """The inbound folders the application declares, checked."""
    app = kitebase.utils.get_app()
    declared = store.options(app)['inbound']
    roots = app.media.roots if app.media is not None else {}
    Container = app.models['Container']
    out = []
    with access.system(), app.get_session() as session:
        for name, spec in declared.items():
            if not isinstance(spec, dict) or not spec.get('root') or not spec.get('container'):
                raise Invalid(f'dms.inbound.{name}: a root and a container are needed')
            root = roots.get(spec['root'])
            if root is None or not isinstance(root.provider, media.FsProvider):
                raise Invalid(f"dms.inbound.{name}: no media root {spec['root']!r} of type fs")
            if session.get(Container, spec['container']) is None:
                raise Invalid(f"dms.inbound.{name}: no container {spec['container']!r}")
            out.append({'name': name, 'path': Path(root.provider.base),
                        'container': spec['container'], 'type': spec.get('type'),
                        'tags': store.clean_tags(spec.get('tags') or [])})
    return out


def _waiting(path: Path, settle: int, now: float) -> Tuple[List[Path], int]:
    """The files of a folder ready to be taken, and how many are still being written."""
    ready, busy = [], 0
    if not path.is_dir():
        return ready, busy
    for entry in sorted(path.iterdir()):
        if entry.name.startswith('.') or not entry.is_file() or _TEMPORARY.search(entry.name):
            continue
        if now - entry.stat().st_mtime < settle:
            busy += 1
        else:
            ready.append(entry)
    return ready, busy


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(_CHUNK), b''):
            h.update(chunk)
    return h.hexdigest()


def _chunks(path: Path):
    with path.open('rb') as f:
        yield from iter(lambda: f.read(_CHUNK), b'')


def _reject(entry: Path, reason: str) -> None:
    """Out of the way, with the reason beside it: a name taken there gets a number."""
    folder = entry.parent / REJECTED
    folder.mkdir(exist_ok=True)
    target, n = folder / entry.name, 1
    while target.exists():
        target = folder / f'{entry.stem}-{n}{entry.suffix}'
        n += 1
    entry.rename(target)
    target.with_name(target.name + '.reason.txt').write_text(reason + '\n', encoding='utf-8')


def _duplicate(container: str, sha256: str) -> Optional[str]:
    """The title of the document of `container` with this content, if any."""
    app = kitebase.utils.get_app()
    Document = app.models['Document']
    with access.system(), app.get_session() as session:
        row = session.query(Document).filter(Document.container_id == container,
                                             Document.sha256 == sha256).first()
        return row.title if row is not None else None


def collect(now: Optional[float] = None) -> Dict[str, Any]:
    """Take what is ready in every inbound folder. Returns, per folder, the
    documents made, the files rejected with their reason and the ones still
    being written, and a message that says it."""
    settle = store.options(kitebase.utils.get_app())['settle']
    now = time.time() if now is None else now
    report, lines, touched = [], [], []
    for folder in folders():
        ready, busy = _waiting(folder['path'], settle, now)
        made, rejected = 0, []
        for entry in ready:
            reason = None
            try:
                same = _duplicate(folder['container'], _sha256(entry))
                if same is not None:
                    reason = _f('already in {container}, as {title}',
                                container=folder['container'], title=same)
                else:
                    meta = {'tags': folder['tags']}
                    if folder['type']:
                        meta['type'] = folder['type']
                    doc = store.add_file(folder['container'],
                                         UploadedFile(entry.name, _chunks(entry)),
                                         meta, inbound=folder['name'])
                    touched.append(doc['id'])
            except (Refusal, OSError) as e:
                reason = str(e)
            if reason is None:
                entry.unlink()
                made += 1
            else:
                _reject(entry, reason)
                rejected.append({'name': entry.name, 'reason': reason})
        report.append({'inbound': folder['name'], 'container': folder['container'],
                       'collected': made, 'rejected': rejected, 'waiting': busy})
        lines.append(_f('{name}: {collected} collected, {rejected} rejected, {waiting} still '
                        'being written', name=folder['name'], collected=made,
                        rejected=len(rejected), waiting=busy))
        lines += [f'  {r["name"]}: {r["reason"]}' for r in rejected]
    if not report:
        return {'folders': [], 'message': _('No inbound folder is declared (dms: inbound)'),
                'touched': []}
    total = sum(r['collected'] for r in report)
    refused = sum(len(r['rejected']) for r in report)
    message = _f('{n} documents collected.', n=total)
    if refused:
        message += ' ' + _f('{n} files rejected: they are in .rejected, with the reason.', n=refused)
    return {'folders': report, 'message': message, 'detail': '\n'.join(lines),
            'detail_label': _('Folder by folder'), 'touched': touched}
