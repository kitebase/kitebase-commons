"""What the explorer reads: the tree of the tags, the views, the tags offered
while typing; and the documents of a tag or a container as a page shows them. Everything goes through `query` as the caller, so the record
rules decide: a tag is seen where a document that carries it is seen (or when
proposed), a node counts only the documents the caller sees, and one with
none does not appear.

A node comes with the filter that shows its documents, in the querybuilder's
syntax, for the list beside the tree to apply as it is.
"""
import logging
from typing import Any, Dict, List, Optional

import kitebase.utils
from kitebase.errors import Invalid
from kitebase.i18n import _
from tags.model import SEPARATOR, name_key

from dms import disk as fmt
from dms import store

log = logging.getLogger(__name__)


def _query(query: Dict[str, Any]) -> List[List[Any]]:
    reply = kitebase.utils.get_app().call('query', {'query': query})
    if reply.get('status') != 'success':
        raise Invalid(reply.get('message') or 'The query was refused')
    return reply['data'][1]


def _scope(container: Optional[str]) -> List[Any]:
    """The conditions of the container chosen above the tree, if any."""
    return [{'container_id': container}] if container else []


def _count(conditions: List[Any]) -> int:
    query = {'table': 'Document', 'select': ['count(Document.id) as n']}
    if conditions:
        query['filters'] = {'conditions': conditions}
    return _query(query)[0][0]


def _visible_tags() -> List[Dict[str, Any]]:
    rows = _query({'table': 'DocumentTag',
                   'select': ['DocumentTag.id', 'DocumentTag.name',
                              'DocumentTag.name_key', 'DocumentTag.proposed']})
    return [{'id': r[0], 'name': r[1], 'key': r[2], 'proposed': bool(r[3])} for r in rows]


# ── Tags ──────────────────────────────────────────────────────────────────────

def tag_children(node: str = '', container: Optional[str] = None) -> List[Dict[str, Any]]:
    """The children of a node of the tags, `''` for the root: one level,
    counted in `container` when one is chosen.

    A child is a piece of a path, written as the first tag under it spells
    it; its filter takes the tags of its whole subtree. A proposed tag shows
    with no documents, and the nodes above it, so there is a place to put the
    first one.
    """
    base = name_key(node) if node else ''
    prefix = base + SEPARATOR if base else ''
    tags = [t for t in _visible_tags() if t['key'].startswith(prefix)]
    children: Dict[str, Dict[str, Any]] = {}
    for tag in sorted(tags, key=lambda t: t['key']):
        depth = len(base.split(SEPARATOR)) if base else 0
        keys, names = tag['key'].split(SEPARATOR), tag['name'].split(SEPARATOR)
        child_key = SEPARATOR.join(keys[:depth + 1])
        child = children.setdefault(child_key, {
            'id': SEPARATOR.join(names[:depth + 1]), 'label': names[depth],
            'ids': [], 'leaf': True, 'proposed': False})
        child['ids'].append(tag['id'])
        child['leaf'] = child['leaf'] and len(keys) == depth + 1
        child['proposed'] = child['proposed'] or tag['proposed']
    nodes = []
    for child in children.values():
        conditions = _scope(container) + [{'tags': ['any_of', child.pop('ids')]}]
        count = _count(conditions)
        if count or child['proposed']:
            nodes.append({**child, 'count': count, 'filter': {'conditions': conditions}})
    return nodes


def suggest(text: str = '', limit: int = 20) -> List[str]:
    """The tags offered while typing: the proposed first, then those in use,
    the ones whose path or a piece of it starts with `text`."""
    wanted = name_key(text) if text and text.strip() else ''

    def matches(key: str) -> bool:
        return not wanted or key.startswith(wanted) or any(
            piece.startswith(wanted) for piece in key.split(SEPARATOR))

    found = [t for t in _visible_tags() if matches(t['key'])]
    found.sort(key=lambda t: (not t['proposed'], t['key']))
    return [t['name'] for t in found[:limit]]


def _container_labels() -> Dict[str, str]:
    """The labels of the containers, which every user of the documents reads."""
    rows = _query({'table': 'Container', 'select': ['Container.id', 'Container.label']})
    return {r[0]: r[1] or r[0] for r in rows}


# ── Views ─────────────────────────────────────────────────────────────────────

def _columns() -> set:
    table = kitebase.utils.get_app().tables['Document']
    return {col.name for col in table.effective_columns}


# Always there, first: the documents still without a type, the inbox of each
# container. A view the application declares with the same id replaces it.
TO_CLASSIFY = {'id': 'to_classify', 'label': 'To classify',
               'filter': {'conditions': [{'type': ['isnull']}]}, 'group_by': ['container_id']}


def views() -> List[Dict[str, Any]]:
    """The views: To classify, then the ones the application declares under
    `dms: views`, checked."""
    columns = _columns()
    out, seen = [], set()
    declared = store.options(kitebase.utils.get_app())['views']
    if not any(isinstance(v, dict) and v.get('id') == TO_CLASSIFY['id'] for v in declared):
        declared = [dict(TO_CLASSIFY, label=_(TO_CLASSIFY['label']))] + declared
    for view in declared:
        if not isinstance(view, dict) or not view.get('id') or view['id'] in seen:
            raise Invalid(f'dms.views: each view needs an id of its own ({view!r})')
        seen.add(view['id'])
        found = view.get('filter') or {}
        if not isinstance(found, dict):
            raise Invalid(f"dms.views.{view['id']}: the filter is a mapping")
        conditions = (list(found['conditions']) if 'conditions' in found
                      else [{k: v} for k, v in found.items()])
        group_by = view.get('group_by') or []
        if isinstance(group_by, str):
            group_by = [group_by]
        unknown = [c for c in group_by if c not in columns]
        if unknown:
            raise Invalid(f"dms.views.{view['id']}: Document has no column {', '.join(unknown)}")
        out.append({'id': view['id'], 'label': view.get('label') or view['id'],
                    'conditions': conditions, 'group_by': list(group_by)})
    return out


def view_children(view_id: Optional[str] = None, path: Optional[List[Any]] = None,
                  container: Optional[str] = None) -> List[Dict[str, Any]]:
    """The views, or the next level of one: a GROUP BY on its next column,
    under the values `path` already chose, in `container` when one is chosen."""
    declared = views()
    scope = _scope(container)
    if not view_id:
        return [{'id': v['id'], 'label': v['label'], 'leaf': not v['group_by'],
                 'count': _count(scope + v['conditions']),
                 'filter': {'conditions': scope + v['conditions']}} for v in declared]
    view = next((v for v in declared if v['id'] == view_id), None)
    if view is None:
        raise Invalid(f'No view {view_id!r}')
    path = list(path or [])
    if len(path) >= len(view['group_by']):
        return []
    conditions = scope + view['conditions'] + [{c: v} for c, v in zip(view['group_by'], path)]
    column = view['group_by'][len(path)]
    query = {'table': 'Document',
             'select': [f'Document.{column}', 'count(Document.id) as n'],
             'group_by': [f'Document.{column}'], 'order_by': [f'Document.{column}']}
    if conditions:
        query['filters'] = {'conditions': conditions}
    leaf = len(path) + 1 == len(view['group_by'])
    names = _container_labels() if column == 'container_id' else {}
    return [{'id': value, 'label': '' if value is None else names.get(value, str(value)), 'leaf': leaf,
             'count': count, 'path': path + [value],
             'filter': {'conditions': conditions + [{column: value}]}}
            for value, count in _query(query)]


# ── Documents for a page ─────────────────────────────────────────────────────

KINDS = ('file', 'note', 'link')
ORDERS = {'title': [['Document.title', 'asc']], 'newest': [['Document.created_at', 'desc']]}


def _tag_id(tag: str) -> Optional[Any]:
    """The id of a tag the caller sees, by its name; None if there is none."""
    rows = _query({'table': 'DocumentTag', 'select': ['DocumentTag.id'],
                   'filters': {'conditions': [{'name_key': name_key(tag)}]}})
    return rows[0][0] if rows else None


def documents(container: Optional[str] = None, tag: Optional[str] = None,
              type: Optional[str] = None, kind: Optional[str] = None,
              uuid: Optional[str] = None,
              variants: Optional[Dict[str, str]] = None, order: str = 'title',
              offset: int = 0, limit: Optional[int] = None) -> Dict[str, Any]:
    """The documents the caller sees in `container`, under `tag` (its subtree)
    and of `type` and `kind`, or the one of `uuid`, as {records, total}: the row, the envelope's tags
    and fields, and a signed URL to open it (a link's own URL), plus one per
    entry of `variants`, `{name: variant}`, for the images.

    A tag nobody shows the caller is no documents, not an error: the page of
    a site reads the same whoever looks.
    """
    if kind is not None and kind not in KINDS:
        raise Invalid(f"'kind' is one of {', '.join(KINDS)}")
    if order not in ORDERS:
        raise Invalid(f"'order' is one of {', '.join(ORDERS)}")
    if variants is not None and not isinstance(variants, dict):
        raise Invalid("'variants' is a mapping of output names to media variants")
    conditions: List[Any] = _scope(container)
    for column, value in (('type', type), ('kind', kind), ('uuid', uuid)):
        if value:
            conditions.append({column: value})
    if tag:
        found = _tag_id(tag)
        if found is None:
            return {'records': [], 'total': 0}
        conditions.append({'tags': ['any_of', [found]]})
    query: Dict[str, Any] = {
        'table': 'Document', 'order_by': ORDERS[order],
        'select': ['Document.uuid', 'Document.kind', 'Document.title', 'Document.type',
                   'Document.container_id', 'Document.path', 'Document.url',
                   'Document.format', 'Document.mime']}
    if conditions:
        query['filters'] = {'conditions': conditions}
    total = _count(conditions)
    if limit:
        query.update(limit=limit, offset=offset)
    elif offset:
        query['offset'] = offset

    app = kitebase.utils.get_app()
    disk = store.disk_of(app)
    records = []
    for uuid, kind_, title, type_, container_id, path, url, format_, mime in _query(query):
        try:
            envelope = disk.read(path) or {}
        except (fmt.DiskError, OSError) as e:
            log.warning('dms: %s is not on disk (%s): run the reindex', path, e)
            envelope = {}
        record = {'uuid': uuid, 'kind': kind_, 'title': title, 'type': type_,
                  'container_id': container_id, 'format': format_, 'mime': mime,
                  'tags': envelope.get('tags') or [], 'fields': envelope.get('fields') or {}}
        if kind_ == 'link':
            record['url'] = url
        elif kind_ == 'file':
            ref = f'{store.ROOT}:{path}'
            record['url'] = app.media.url(ref)
            image = (mime or '').startswith('image/')
            for name, variant in (variants or {}).items():
                record[name] = app.media.url(ref, variant) if image else record['url']
        records.append(record)
    return {'records': records, 'total': total}
