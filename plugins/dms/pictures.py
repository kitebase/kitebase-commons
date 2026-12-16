"""The pictures in the text of a note.

A note names a picture as any markdown does, by the path of the file from the note:
`![The spine](spine.jpg)` for one beside it, `../11/spine.jpg` for one of another month.
So the file reads the same in any editor. Here that path becomes a document, of the
container of the note and no other, and the document an address a browser opens.
"""
import posixpath
import re
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import unquote

import kitebase.utils

from dms import explore, store

# ![text](address "caption"), the address between < > when it holds a space
PICTURE = re.compile(r'(!\[(?:[^\[\]\\]|\\.)*\]\()(<[^<>\n]*>|[^\s()]+)')
# The pictures offered to whoever is writing
OFFERED = 40


def path_of(note: str, src: str) -> Optional[str]:
    """The path of the document that `src` names in the note at `note`; None for an
    address of elsewhere, and for a path that leaves the container."""
    src = unquote(src.strip('<>'))
    if not src or src.startswith(('/', '#')) or re.match(r'[A-Za-z][A-Za-z0-9+.-]*:', src):
        return None
    path = posixpath.normpath(posixpath.join(posixpath.dirname(note), src))
    return path if path.split('/')[0] == note.split('/')[0] else None


def named(note: str, body: str) -> Dict[str, str]:
    """The pictures a text names, {as written: path}."""
    found = {src.strip('<>'): path_of(note, src) for _, src in PICTURE.findall(body or '')}
    return {src: path for src, path in found.items() if path}


def with_addresses(body: str, addresses: Dict[str, str]) -> str:
    """The text with the pictures of `addresses`, {as written: URL}, at their URL."""
    def one(m: 're.Match[str]') -> str:
        return m.group(1) + addresses.get(m.group(2).strip('<>'), m.group(2))
    return PICTURE.sub(one, body or '')


def addresses(note: str, body: str, images: Callable[[List[str]], List[str]],
              variant: str = '') -> Dict[str, str]:
    """The URL of each picture a text names, {as written: URL}: `images(paths)` says
    which paths are images the reader may see."""
    wanted = named(note, body)
    seen = set(images(sorted(set(wanted.values())))) if wanted else set()
    media = kitebase.utils.get_app().media
    return {src: media.url(f'{store.ROOT}:{path}', variant)
            for src, path in wanted.items() if path in seen}


def visible(paths: List[str]) -> List[str]:
    """Those of `paths` that are images the caller sees."""
    return [r[0] for r in explore._query({
        'table': 'Document', 'select': ['Document.path'],
        'filters': {'conditions': [{'path': ['in', paths]}, {'mime': ['like', 'image/%']}]}})]


def offered(uuid: str, words: str = '') -> List[Dict[str, Any]]:
    """The pictures of the container of a note, the last first, as whoever writes it puts
    them in the text: the `src` to write, the `url` and a small `thumb`, a `label`."""
    doc = store.get(uuid)
    conditions: List[Any] = [{'container_id': doc['container_id']}, {'kind': 'file'},
                             {'mime': ['like', 'image/%']}]
    if words:
        conditions.append({'title': ['ilike', f'%{words}%']})
    media = kitebase.utils.get_app().media
    out = []
    for path, title in explore._query({
            'table': 'Document', 'select': ['Document.path', 'Document.title'],
            'filters': {'conditions': conditions}, 'limit': OFFERED,
            'order_by': [['Document.created_at', 'desc'], ['Document.id', 'desc']]}):
        ref = f'{store.ROOT}:{path}'
        out.append({'src': posixpath.relpath(path, posixpath.dirname(doc['path'])), 'label': title,
                    'url': media.url(ref), 'thumb': media.url(ref, media.list_variant or '')})
    return out
