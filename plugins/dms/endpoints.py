"""The documents as a client changes them. Reading lists goes through `query`
like any table, with the record rules of the containers; these endpoints are
the writes, which pass through the disk first (dms.store), and the reading of
one document with its envelope.

`dms_upload` is called through the upload route with a `file`; the others
through the dispatcher. A document is named by its `uuid`.
"""
from kitebase.endpoints import endpoint
from kitebase.errors import Invalid
from kitebase.media import UploadedFile

from dms import store


def _ok(data):
    return {'status': 'success', 'code': 200, 'data': data}


def _text(data, key, required=True):
    value = data.get(key)
    if value is None and not required:
        return None
    if not isinstance(value, str) or not value:
        raise Invalid(f"'{key}' is required")
    return value


@endpoint('dms_container_create', access='Container.create')
def dms_container_create(data):
    return _ok(store.create_container(_text(data, 'id'), _text(data, 'label')))


@endpoint('dms_upload', access='Document.create')
def dms_upload(data):
    upload = data.get('file')
    if not isinstance(upload, UploadedFile):
        raise Invalid('A file is uploaded through the upload route, not the dispatcher')
    meta = {k: data[k] for k in ('title', 'type') if data.get(k)}
    return _ok(store.add_file(_text(data, 'container'), upload, meta))


@endpoint('dms_note_create', access='Document.create')
def dms_note_create(data):
    return _ok(store.add_note(_text(data, 'container'), _text(data, 'title'),
                              data.get('body') or '', data.get('meta') or {}))


@endpoint('dms_link_create', access='Document.create')
def dms_link_create(data):
    return _ok(store.add_link(_text(data, 'container'), _text(data, 'title'),
                              _text(data, 'url'), data.get('meta') or {}))


@endpoint('dms_get', access='Document.read')
def dms_get(data):
    return _ok(store.get(_text(data, 'uuid')))


@endpoint('dms_update', access='Document.update')
def dms_update(data):
    changes = data.get('changes')
    if not isinstance(changes, dict):
        raise Invalid("'changes' is a mapping of title, type, tags, fields, url")
    return _ok(store.update(_text(data, 'uuid'), changes, data.get('expect')))


@endpoint('dms_note_write', access='Document.update')
def dms_note_write(data):
    return _ok(store.write_body(_text(data, 'uuid'), data.get('body'), data.get('expect')))


@endpoint('dms_move', access='Document.update')
def dms_move(data):
    return _ok(store.move(_text(data, 'uuid'), _text(data, 'container')))


@endpoint('dms_trash', access='Document.delete')
def dms_trash(data):
    return _ok(store.trash(_text(data, 'uuid')))


@endpoint('dms_reindex', access='dms.reindex')
def dms_reindex(data):
    return _ok(store.reindex(verify=data.get('verify', True) is not False))


@endpoint('dms_tree', access='Document.read')
def dms_tree(data):
    """One level of the explorer's tree: `source` tags (under `node`, a path)
    or views (`view` and the `path` of values chosen in it)."""
    from dms import explore
    source = data.get('source') or 'tags'
    if source == 'tags':
        return _ok(explore.tag_children(data.get('node') or ''))
    if source == 'views':
        return _ok(explore.view_children(data.get('view'), data.get('path')))
    raise Invalid("'source' is tags or views")


@endpoint('dms_tags', access='Document.read')
def dms_tags(data):
    """The tags offered while typing `text`: the proposed first, then those in use."""
    from dms import explore
    return _ok(explore.suggest(data.get('text') or ''))
