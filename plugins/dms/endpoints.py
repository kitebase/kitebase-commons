"""The documents as a client changes them. Reading lists goes through `query`
like any table, with the record rules of the containers; these endpoints are
the writes, which pass through the disk first (dms.store), and the reading of
one document with its envelope.

`dms_upload` is called through the upload route with a `file`; the others
through the dispatcher. A document is named by its `uuid`.
"""
from kitebase import access
from kitebase.endpoints import endpoint
from kitebase.errors import Invalid
from kitebase.i18n import _f
from kitebase.media import UploadedFile

from dms import card, pictures, store


def _ok(data):
    return {'status': 'success', 'code': 200, 'data': data}


def _meta(data):
    """What a creation says of the document besides its body: in `meta`, or
    beside the other parameters as a dialog sends them."""
    meta = data.get('meta')
    if isinstance(meta, dict):
        return meta
    return {k: data[k] for k in ('type', 'tags') if data.get(k)}


def _text(data, key, required=True):
    value = data.get(key)
    if value is None and not required:
        return None
    if not isinstance(value, str) or not value:
        raise Invalid(f"'{key}' is required")
    return value


def _created(doc):
    """A new document as a dialog's answer: a word for the box beside the data."""
    return dict(doc, message=_f('{title} is in {container}.', title=doc['envelope'].get('title'),
                                container=doc['container_id']))


@endpoint('dms_container_create', access='Container.create')
def dms_container_create(data):
    """Make a container, open to everybody: `id` is its folder, `label` its name."""
    return _ok(store.create_container(_text(data, 'id'), _text(data, 'label')))


@endpoint('dms_container_readers', access='dms.share')
def dms_container_readers(data):
    """The dialog of who sees a container (`id`), then its readers written."""
    return _ok(card.readers_dialog(_text(data, 'id')))


@endpoint('dms_container_readers_set', access='dms.share')
def dms_container_readers_set(data):
    """Give a container (`id`) to `readers`, user names; none opens it."""
    done = store.set_readers(_text(data, 'id'), data.get('readers') or [])
    return _ok(dict(done, message=card.readers_message(done)))


@endpoint('dms_upload', access='Document.create')
def dms_upload(data):
    """Add a file to a `container`, through the upload route.

    `title`, `type`, `tags` and `fields` may come beside it or inside `meta`; without a
    title it takes the name of the file."""
    upload = data.get('file')
    if not isinstance(upload, UploadedFile):
        raise Invalid('A file is uploaded through the upload route, not the dispatcher')
    meta = dict(_meta(data), **({'title': data['title']} if data.get('title') else {}))
    if 'tags' in meta:
        # From the dialog, as the widget keeps them: keys and new names
        meta['tags'] = card.tag_names(meta['tags'])
    return _ok(_created(store.add_file(_text(data, 'container'), upload, meta)))


@endpoint('dms_note_create', access='Document.create')
def dms_note_create(data):
    """Write a note in a `container`: `title`, and `body` in markdown.

    With `open` it answers with the page of the note, to go on writing it."""
    doc = store.add_note(_text(data, 'container'), _text(data, 'title'),
                         data.get('body') or '', _meta(data))
    # From the dialog: straight to its page, to write it
    return _ok(card.open_note(doc) if data.get('open') else _created(doc))


@endpoint('dms_link_create', access='Document.create')
def dms_link_create(data):
    """Keep a web address as a document of a `container`: `title` and `url`."""
    return _ok(_created(store.add_link(_text(data, 'container'), _text(data, 'title'),
                                       _text(data, 'url'), _meta(data))))


@endpoint('dms_get', access='Document.read')
def dms_get(data):
    """A document by its `uuid`: its data, tags and fields, and the body when it is a note.

    `digest` is the state it was read in, which a change sends back as `expect`."""
    return _ok(store.get(_text(data, 'uuid')))


@endpoint('dms_update', access='Document.update')
def dms_update(data):
    """Change what is written about a document, `uuid`: `changes` holds title, type, tags, fields
    or url.

    `expect` is the `digest` it was read with: if someone changed it meanwhile, it is a
    conflict and nothing is written."""
    changes = data.get('changes')
    if not isinstance(changes, dict):
        raise Invalid("'changes' is a mapping of title, type, tags, fields, url")
    return _ok(store.update(_text(data, 'uuid'), changes, data.get('expect')))


@endpoint('dms_note_write', access='Document.update')
def dms_note_write(data):
    """Write the `body` of a note, `uuid`; `expect` is the digest it was read with, as in
    `dms_update`."""
    return _ok(store.write_body(_text(data, 'uuid'), data.get('body'), data.get('expect')))


@endpoint('dms_text', access='Document.read')
def dms_text(data):
    """A text file for its page (`uuid`): the text, its encoding, the digest."""
    return _ok(store.read_text(_text(data, 'uuid')))


@endpoint('dms_text_write', access='Document.update')
def dms_text_write(data):
    """A text file written back (`uuid`, `body`), if its envelope is still the
    one read (`expect`), in its encoding and with its line endings."""
    return _ok(store.write_text(_text(data, 'uuid'), data.get('body'), data.get('expect')))


@endpoint('dms_move', access='Document.update')
def dms_move(data):
    """Move a document, `uuid`, to another `container`: it takes the right to change it here
    and to create it there."""
    return _ok(store.move(_text(data, 'uuid'), _text(data, 'container')))


@endpoint('dms_trash', access='Document.delete')
def dms_trash(data):
    """Put a document, `uuid`, in the trash of its container. The file stays on the disk, out
    of the index."""
    return _ok(store.trash(_text(data, 'uuid')))


@endpoint('dms_reindex', access='dms.reindex')
def dms_reindex(data):
    """Align the tables with the disk, which is the source: rows added, changed and removed.

    What does not add up is reported and not repaired. `verify: false` skips the check of
    the content of each file."""
    return _ok(store.reindex(verify=data.get('verify', True) is not False))


@endpoint('dms_tree', access='Document.read')
def dms_tree(data):
    """One level of the explorer's tree: `source` tags (under `node`, a path)
    or views (`view` and the `path` of values chosen in it), in `container`
    when one is chosen."""
    from dms import explore
    source = data.get('source') or 'tags'
    container = data.get('container') or None
    if source == 'tags':
        return _ok(explore.tag_children(data.get('node') or '', container))
    if source == 'views':
        return _ok(explore.view_children(data.get('view'), data.get('path'), container))
    raise Invalid("'source' is tags or views")


@endpoint('dms_documents', access='Document.read')
def dms_documents(data):
    """The documents of a `container` or a `tag`, of a `type` or `kind`, or one by
    its `uuid`, with their URLs (and `variants` of the images): what a page or
    an app lists."""
    from dms import explore
    keys = ('container', 'tag', 'type', 'kind', 'uuid', 'variants', 'order')
    return _ok(explore.documents(**{k: data[k] for k in keys if data.get(k)},
                                 offset=int(data.get('offset') or 0),
                                 limit=int(data['limit']) if data.get('limit') else None))


@endpoint('dms_tags', access='Document.read')
def dms_tags(data):
    """The tags offered while typing `text`: the proposed first, then those in use."""
    from dms import explore
    return _ok(explore.suggest(data.get('text') or ''))


# ── The screens: dialogs, the card, the classification ───────────────────────

def _ids(data):
    return data.get('ids') or ([data['id']] if data.get('id') is not None else [])


@endpoint('dms_new', access='Document.create')
def dms_new(data):
    """The dialog of a new document: `kind` file, note or link."""
    return _ok(card.new(data.get('kind'), data.get('container')))


@endpoint('dms_container_new', access='Container.create')
def dms_container_new(data):
    """The dialog of a new container; `dms_container_create` takes what is written there."""
    return _ok(card.new_container())


@endpoint('dms_card', access='Document.read')
def dms_card(data):
    """One document as its card shows it: by `uuid`, or by the `id` of its row."""
    if data.get('uuid'):
        return _ok(card.card(_text(data, 'uuid')))
    return _ok(card.card(card.uuid_of(data.get('id'))))


@endpoint('dms_card_save', access='Document.update')
def dms_card_save(data):
    """Save the card of a document: `data` holds its `uuid`, title, type, tags, and the
    `digest` it was read with."""
    values = data.get('data')
    if not isinstance(values, dict):
        raise Invalid("'data' is the card's values")
    return _ok(card.save(_text(values, 'uuid'), values))


@endpoint('dms_classify', access='Document.update')
def dms_classify(data):
    """The dialog that classifies the ticked documents (`ids`)."""
    return _ok(card.classify(_ids(data)))


@endpoint('dms_classify_apply', access='Document.update')
def dms_classify_apply(data):
    """Give a type to the documents ticked, and add or take away tags.

    Each is written on its own: one that cannot be is reported, the others go ahead."""
    return _ok(card.classify_apply(_ids(data), data))


@endpoint('dms_containers', access='Document.read')
def dms_containers(data):
    """The containers the caller reads, for the choice above the tree."""
    return _ok(card.containers())


@endpoint('dms_note', access='Document.read')
def dms_note(data):
    """A note for its page (`uuid`): the body, rendered too, the pictures it names with
    their addresses, and the digest."""
    return _ok(card.note(_text(data, 'uuid')))


@endpoint('dms_note_pictures', access='Document.read')
def dms_note_pictures(data):
    """The pictures that can go in a note (`uuid`): the images of its container, the last
    first, those with the `words` in their title when there are some. Each has the `src`
    to write in the text, its `url`, a small `thumb` and a `label`."""
    return _ok(pictures.offered(_text(data, 'uuid'), str(data.get('words') or '')))


@endpoint('dms_move_to', access='Document.update')
def dms_move_to(data):
    """The dialog that moves the ticked documents (`ids`) to another container."""
    return _ok(card.move(_ids(data)))


@endpoint('dms_move_apply', access='Document.update')
def dms_move_apply(data):
    """Move the documents ticked to a `container`.

    When other people would see them there, it asks first and goes ahead with
    `confirmed`. Each move is judged on its own."""
    return _ok(card.move_apply(_ids(data), data.get('container'), data.get('confirmed') is True))


@endpoint('dms_collect', access='dms.collect')
def dms_collect(data):
    """Take what is ready in the inbound folders (dms.inbound)."""
    from dms import inbound
    return _ok(inbound.collect())



@endpoint('dms_types', access='Document.read')
def dms_types(data):
    """The catalog of the document types, with their fields: what the card
    shows under a type."""
    from dms import doctypes
    return _ok(doctypes.catalog())


@endpoint('dms_type_choices', access='Document.read')
def dms_type_choices(data):
    """The types as the choices of a type field."""
    from dms import doctypes
    return _ok([{'value': code, 'label': t['label']} for code, t in doctypes.catalog().items()])



@endpoint('dms_search', access='Document.read')
def dms_search(data):
    """The dialog of a search by fields: a type, and the values its fields hold."""
    return _ok(card.search_dialog())


@endpoint('dms_search_apply', access='Document.read')
def dms_search_apply(data):
    """The documents of a `type` whose `fields` match, as a page of results."""
    return _ok(card.search(data.get('type'), data.get('fields')))


# ── The fascicolo of a record (links.py) ─────────────────────────────────────
# Each checks the record and the document itself: who reads a record may read
# its fascicolo without using the documents.

@endpoint('dms_record', access=access.PER_TABLE)
def dms_record(data):
    """The documents of a record (`model`, `id`) the user sees."""
    from dms import links
    return _ok(links.record(data))


@endpoint('dms_record_link', access=access.PER_TABLE)
def dms_record_link(data):
    """Link the document `uuid` to the record (`model`, `id`), with a `role`."""
    from dms import links
    return _ok(links.link(data))


@endpoint('dms_record_unlink', access=access.PER_TABLE)
def dms_record_unlink(data):
    """Take a document, `uuid`, out of the documents of a record (`model`, `id`). The document
    stays where it is."""
    from dms import links
    return _ok(links.unlink(data))


@endpoint('dms_record_upload', access=access.PER_TABLE)
def dms_record_upload(data):
    """A file uploaded from the record, through the upload route, then linked:
    into `container`, or where the table's `dms.links` says."""
    from dms import links
    upload = data.get('file')
    if not isinstance(upload, UploadedFile):
        raise Invalid('A file is uploaded through the upload route, not the dispatcher')
    meta = dict(_meta(data), **({'title': data['title']} if data.get('title') else {}))
    if 'tags' in meta:
        meta['tags'] = card.tag_names(meta['tags'])
    return _ok(links.upload(data, upload, meta))


@endpoint('dms_document_links', access='Document.read')
def dms_document_links(data):
    """The records a document (`uuid`) is linked to, those the user reads, and
    whether there is a table the user may link it to."""
    from dms import links
    return _ok({'links': links.of_document(_text(data, 'uuid')),
                'can_link': bool(links.targets())})


@endpoint('dms_link_targets', access='Document.read')
def dms_link_targets(data):
    """The tables a document may be linked to, with their roles."""
    from dms import links
    return _ok(links.targets())


@endpoint('dms_record_open', access=access.PER_TABLE)
def dms_record_open(data):
    """The command of a list: the fascicolo of its row (`table`, `id`) on the stack."""
    from dms import links
    return _ok(links.open_record(data))


@endpoint('dms_record_new', access=access.PER_TABLE)
def dms_record_new(data):
    """The dialog of a file uploaded from the record (`model`, `id`)."""
    from dms import links
    return _ok(links.upload_dialog(data))


@endpoint('dms_record_pick', access='Document.read')
def dms_record_pick(data):
    """The dialog that links a document that exists to the record."""
    from dms import links
    return _ok(links.pick_dialog(data))


@endpoint('dms_record_role', access=access.PER_TABLE)
def dms_record_role(data):
    """The role of a document (`uuid` or the row `document_id`) about to be
    linked to the record (`model`, `id`): the last step of a pick."""
    from dms import links
    return _ok(links.role_dialog(data))


@endpoint('dms_link_to', access='Document.read')
def dms_link_to(data):
    """From the document (`uuid`): the table, then the record to link it to."""
    from dms import links
    return _ok(links.link_to_dialog(data))
