"""The documents of a record: its fascicolo.

A document is linked to a record of a table that asks for it, through a
bridge plugin that declares on the table:

    Partner:
      dms.links:
        upload_to: partners          # where a file uploaded from the record goes
        roles: [contract, invoice]   # what the role is offered as

`dms.links: {}` is enough to link; a table that does not declare it is not
linked to, so the documents reach only the tables chosen for them. A table
may name the foreign keys its documents reach too:

    Opportunity:
      dms.links:
        follow: [partner_id]         # the quote of an opportunity is the customer's too

A document linked to an opportunity is then linked to its partner as well,
with the same role, and the partner's parents in turn when its table follows
some: the fascicolo of a customer holds what concerns it. Each is a link of its
own, taken away on its own; one already there keeps its role. The link
lives in the database (DocumentLink), the document on disk: a link names the
document by uuid, and a rebuild of the documents from the disk finds it again.

Who sees what. The record is read with the user's permissions, then its
documents are those the user reads: through `Document.read` for whoever uses
the documents, and the open containers for whoever does not (a salesperson
who uses only the partners). A restricted container stays its own: its
documents are not in the fascicolo of whoever does not see it, so two people
may see two fascicoli of the same record.

Who links. Whoever may change the record (kitebase.refs.check_writable) and
sees the document. A file uploaded from the record goes to the container the
user chooses, judged by the rules of the documents, or to `upload_to`, the
place the bridge named for it: there it is the system's write, once the
record is writable, so whoever works on the record files a document in it
without the explorer.
"""
from typing import Any, Dict, Iterable, List, Optional, Tuple

from sqlalchemy import String, cast, func, inspect, select

import kitebase.context
import kitebase.utils
from kitebase import access
from kitebase.endpoint_db import coerce_value
from kitebase.errors import Invalid, NotFound
from kitebase.i18n import _, _f
from kitebase.refs import check_readable, check_writable, label

from dms import store

KEY = 'dms.links'

# The list a document to link is chosen from: the documents, with the search
# in their text
PICK_PAGE = 'dms_documents'


def options(model: str) -> Optional[Dict[str, Any]]:
    """What a table declares under `dms.links`, or None when it is not linked."""
    table = kitebase.utils.get_app().tables.get(model)
    if table is None:
        return None
    value = table.attributes.get(KEY)
    if value is None or value is False:
        return None
    return value if isinstance(value, dict) else {}


def targets() -> List[Dict[str, Any]]:
    """The tables a document may be linked to, as "Link to..." offers them:
    those the user reads, with their roles."""
    app = kitebase.utils.get_app()
    out = []
    for model, table in app.tables.items():
        opts = options(model)
        if opts is None or not access.can(f'{model}.read'):
            continue
        out.append({'model': model, 'label': _(table.attributes.get('label') or model),
                    'roles': list(opts.get('roles') or [])})
    return sorted(out, key=lambda t: t['label'].lower())


def _linkable(model: str) -> Dict[str, Any]:
    opts = options(model)
    if opts is None:
        raise Invalid(_f('Documents are not linked to {model}', model=model))
    return opts


def _record(data: Dict[str, Any]) -> Tuple[str, str]:
    model, record_id = data.get('model'), data.get('id')
    if not model or record_id in (None, ''):
        raise Invalid(_("'model' and 'id' name the record"))
    return str(model), str(record_id)


def _visible(app: Any) -> Any:
    """The documents of a fascicolo the user sees, as a clause; None for all."""
    Container, Document = app.models['Container'], app.models['Document']
    if access.can('Document.read'):
        return access.row_clause('Document', 'read')
    return Document.container.has(Container.restricted.is_(False))


def count(cls: Any, model: str) -> Any:
    """The documents of each record the user sees, as the expression of a
    virtual column: what a bridge puts on its table, in its model.py,

        class Partner:
            @hybrid_property
            def documents(self):
                ...
            @documents.expression
            def documents(cls):
                return links.count(cls, 'Partner')

    The same number as the fascicolo: built with every query, so with the
    user who asks, and a restricted container counts only for who sees it."""
    app = kitebase.utils.get_app()
    Link, Document = app.models['DocumentLink'], app.models['Document']
    key = inspect(cls).primary_key[0]
    query = (select(func.count(Link.id))
             .join(Document, Document.uuid == Link.document_uuid)
             .where(Link.model == model, Link.record_id == cast(key, String)))
    clause = _visible(app)
    if clause is not None:
        query = query.where(clause)
    # It applies the user's visibility itself: the guard of the query, and of
    # a report's session, does not ask for the tables of the documents
    return access.answers_for(query.correlate(cls).scalar_subquery())


def _documents(session: Any, uuids: Iterable[str], clause: Any) -> Dict[str, Any]:
    """The rows of these documents `clause` lets through (_visible, judged
    for the user before the session of the system reads them), by uuid."""
    Document = kitebase.utils.get_app().models['Document']
    uuids = list(uuids)
    if not uuids:
        return {}
    query = session.query(Document).filter(Document.uuid.in_(uuids))
    if clause is not None:
        query = query.filter(clause)
    return {d.uuid: d for d in query}


def _uuid_of_row(row_id: Any) -> Optional[str]:
    """The uuid of a document the picker gave by its row: through the user's
    reading, so a row out of sight is no document."""
    if row_id in (None, ''):
        return None
    from dms import card
    return card.uuid_of(row_id)


def _document(uuid: Any) -> str:
    """The uuid of a document the user sees, or NotFound."""
    uuid = str(uuid or '')
    app = kitebase.utils.get_app()
    clause = _visible(app)
    with access.system(), app.get_session() as session:
        if uuid not in _documents(session, [uuid], clause):
            raise NotFound(_f('No document {uuid}', uuid=uuid))
    return uuid


def record(data: Dict[str, Any]) -> Dict[str, Any]:
    """The fascicolo of a record: its documents the user sees, newest link
    first, each with its role and a URL to open it; and what the user may do
    there."""
    model, record_id = _record(data)
    opts = _linkable(model)
    check_readable(model, record_id)
    try:
        writable = check_writable(model, record_id)
    except (access.AccessDenied, NotFound):
        writable = False
    app = kitebase.utils.get_app()
    Link = app.models['DocumentLink']
    clause = _visible(app)
    items = []
    with access.system(), app.get_session() as session:
        links = (session.query(Link).filter(Link.model == model, Link.record_id == record_id)
                 .order_by(Link.created_at.desc(), Link.id.desc()).all())
        rows = _documents(session, [link.document_uuid for link in links], clause)
        for link in links:
            row = rows.get(link.document_uuid)
            if row is None:
                continue
            items.append({
                'id': row.id, 'uuid': row.uuid, 'kind': row.kind, 'title': row.title,
                'type': row.type, 'container_id': row.container_id,
                'container': row.container.label or row.container_id, 'mime': row.mime,
                'format': row.format,
                'size': row.size, 'role': link.role,
                'url': row.url if row.kind == 'link' else app.media.url(f'{store.ROOT}:{row.path}'),
                'open': _open(row, app),
                'linked_at': link.created_at.isoformat(sep=' ', timespec='minutes')
                if link.created_at else None,
                'linked_by': label('User', link.author_id) if link.author_id is not None else None,
            })
    return {'model': model, 'id': record_id, 'documents': items,
            'roles': list(opts.get('roles') or []), 'upload_to': opts.get('upload_to'),
            'writable': writable,
            # What the fascicolo offers: uploading needs a place to put the
            # file, linking one that exists needs the documents to choose from
            'can_upload': writable and bool(_upload_places(opts)),
            'can_pick': writable and access.can('Document.read'),
            # The card of a document is for whoever uses the documents; the
            # others open the file itself
            'can_card': access.can('Document.read')}


def _open(row: Any, app: Any) -> Dict[str, Any]:
    """How a document of the fascicolo opens, as the card says (dms.open)."""
    from dms import card
    file = row.url if row.kind == 'link' else app.media.url(f'{store.ROOT}:{row.path}')
    url, how = card._opening({'kind': row.kind, 'url': file, 'uuid': row.uuid, 'mime': row.mime,
                              'format': row.format})
    return dict({'url': url, 'how': how}, **({'file': file} if how == 'text' else {}))


def _upload_places(opts: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The containers a file uploaded from the record may go to: the table's
    `upload_to` first, then those the user writes in, as choices."""
    from dms import card
    places = card.containers() if access.can('Document.create') else []
    upload_to = opts.get('upload_to')
    if upload_to:
        app = kitebase.utils.get_app()
        with access.system(), app.get_session() as session:
            row = session.get(app.models['Container'], upload_to)
        if row is not None:
            places = [{'value': row.id, 'label': row.label or row.id}] + \
                [p for p in places if p['value'] != row.id]
    return places


def _role_field(view: Dict[str, Any], roles: List[str]) -> None:
    """The role offered as the table's roles, when it has some: free text otherwise."""
    for section in view.get('layout') or []:
        for field in section.get('fields') or []:
            if field.get('name') == 'role' and roles:
                field['widget'] = 'combobox'
                field['choices'] = [{'value': r, 'label': _(r)} for r in roles]


def _dialog(view_id: str, title: str, values: Dict[str, Any], roles: List[str],
            then: Dict[str, Any]) -> Dict[str, Any]:
    from kitebase.flow import form_view
    view, defaults = form_view(view_id)
    _role_field(view, roles)
    return {'action': 'form', 'title': title, 'view': view,
            'values': dict(defaults, **values), 'then': then}


def open_record(data: Dict[str, Any]) -> Dict[str, Any]:
    """The fascicolo of the row a list command names (`table`, `id`), as a
    page on the stack: what the split beside the list shows, with room."""
    model, record_id = data.get('table') or data.get('model'), data.get('id')
    if record_id in (None, ''):
        raise Invalid(_('Pick a row first'))
    model, record_id = _record({'model': model, 'id': record_id})
    _linkable(model)
    check_readable(model, record_id)
    return {'action': 'stack_push', 'panel': 'dms_record',
            'props': {'model': model, 'id': record_id, 'heading': label(model, record_id)}}


def upload_dialog(data: Dict[str, Any]) -> Dict[str, Any]:
    """The dialog of a file uploaded from the record: where it goes, its
    role and its type, then the files."""
    from dms import card
    model, record_id = _record(data)
    opts = _linkable(model)
    check_writable(model, record_id)
    places = _upload_places(opts)
    if not places:
        raise Invalid(_('There is no container you can upload to'))
    result = _dialog('dms_record_upload_form', _('Upload documents'),
                     {'container': places[0]['value']}, list(opts.get('roles') or []),
                     {'action': 'upload', 'op': 'dms_record_upload', 'multiple': True,
                      'params': {'model': model, 'id': record_id},
                      'accept': [f'.{e}' for e in store.options(kitebase.utils.get_app())['accept']]})
    card._with_choices(result['view'], 'container', places)
    return result


def pick_dialog(data: Dict[str, Any]) -> Dict[str, Any]:
    """A document that exists, to link to the record: chosen from the list of
    the documents, with its search and filters, then its role (role_dialog)."""
    model, record_id = _record(data)
    _linkable(model)
    check_writable(model, record_id)
    return {'action': 'pick', 'table': 'Document', 'page': PICK_PAGE, 'param': 'document_id',
            'title': _('Link a document'),
            'then': {'action': 'endpoint', 'op': 'dms_record_role',
                     'params': {'model': model, 'id': record_id}}}


def role_dialog(data: Dict[str, Any]) -> Dict[str, Any]:
    """The role of a document about to be linked to the record, the last step
    of a pick from either side; the role it has, when it is linked already."""
    model, record_id = _record(data)
    opts = _linkable(model)
    check_writable(model, record_id)
    uuid = _document(data.get('uuid') or _uuid_of_row(data.get('document_id')))
    app = kitebase.utils.get_app()
    Link, Document = app.models['DocumentLink'], app.models['Document']
    with access.system(), app.get_session() as session:
        title = session.query(Document.title).filter(Document.uuid == uuid).scalar()
        held = (session.query(Link.role).filter(Link.document_uuid == uuid, Link.model == model,
                                                Link.record_id == record_id).first())
    values = {'role': held[0]} if held and held[0] else {}
    return _dialog('dms_record_role_form',
                   _f('{title} to {record}', title=title, record=label(model, record_id)),
                   values, list(opts.get('roles') or []),
                   {'action': 'endpoint', 'op': 'dms_record_link',
                    'params': {'model': model, 'id': record_id, 'uuid': uuid}})


def link_to_dialog(data: Dict[str, Any]) -> Dict[str, Any]:
    """From the document (`uuid`): the record to link it to. The tables first,
    as a menu, when there are several; then the record, chosen from the list
    of its table; then its role (role_dialog)."""
    uuid = _document(data.get('uuid'))
    found = targets()
    if not found:
        raise Invalid(_('No table you read takes documents'))
    model = data.get('model')
    if not model:
        if len(found) > 1:
            return {'action': 'choose', 'title': _('Link to'), 'options': [
                {'label': t['label'], 'then': {'action': 'endpoint', 'op': 'dms_link_to',
                                               'params': {'uuid': uuid, 'model': t['model']}}}
                for t in found]}
        model = found[0]['model']
    target = next((t for t in found if t['model'] == model), None)
    if target is None:
        raise Invalid(_f('Documents are not linked to {model}', model=model))
    return {'action': 'pick', 'table': model, 'key': _key_of(model), 'param': 'id',
            'title': _f('Link to {table}', table=target['label']),
            'then': {'action': 'endpoint', 'op': 'dms_record_role',
                     'params': {'uuid': uuid, 'model': model}}}


def _key_of(model: str) -> str:
    return inspect(kitebase.utils.get_app().models[model]).primary_key[0].key


def parents(session: Any, model: str, record_id: str) -> List[Tuple[str, str]]:
    """The records a document of this one reaches too: the foreign keys its
    table names under `dms.links: follow`, that are set on the row."""
    app = kitebase.utils.get_app()
    follow = (options(model) or {}).get('follow') or []
    Model, table = app.models.get(model), app.tables.get(model)
    if not follow or Model is None or table is None:
        return []
    key = inspect(Model).primary_key[0].key
    row = session.get(Model, coerce_value(Model, key, record_id))
    if row is None:
        return []
    columns = {col.name: col for col in table.effective_columns}
    found = []
    for name in follow:
        fk = (columns[name].attributes.get('foreign_key') or {}) if name in columns else {}
        target = fk.get('table')
        if target is None:
            raise ValueError(f"{model}: 'dms.links: follow' names {name!r}, "
                             f"which is no foreign key of the table")
        value = getattr(row, name, None)
        if value is not None and options(target.name) is not None:
            found.append((target.name, str(value)))
    return found


_MISSING = object()


def _write_link(session: Any, uuid: str, model: str, record_id: str,
                role: Optional[str]) -> Any:
    """The link, made or with its role changed: one per document and record.
    Then the parents the tables follow, and theirs, once each: a parent
    reached gets the role of the record named, and keeps its own if it was
    already linked. The role the link had, or _MISSING when it is new."""
    Link = kitebase.utils.get_app().models['DocumentLink']
    role = (role or '').strip()[:40] or None
    me = (kitebase.context.current() or {}).get('id')
    row = (session.query(Link).filter(Link.document_uuid == uuid, Link.model == model,
                                      Link.record_id == record_id).one_or_none())
    before = _MISSING if row is None else row.role
    if row is None:
        row = Link(document_uuid=uuid, model=model, record_id=record_id, role=role,
                   author_id=me)
        session.add(row)
    else:
        row.role = role
    seen = {(model, record_id)}
    queue = parents(session, model, record_id)
    while queue:
        target, target_id = queue.pop(0)
        if (target, target_id) in seen:
            continue
        seen.add((target, target_id))
        held = (session.query(Link).filter(Link.document_uuid == uuid, Link.model == target,
                                           Link.record_id == target_id).first())
        if held is None:
            session.add(Link(document_uuid=uuid, model=target, record_id=target_id,
                             role=role, author_id=me))
        queue.extend(parents(session, target, target_id))
    return before


def link(data: Dict[str, Any]) -> Dict[str, Any]:
    """Link the document `uuid` to the record, with a `role`; linked again,
    the role changes."""
    model, record_id = _record(data)
    _linkable(model)
    check_writable(model, record_id)
    uuid = _document(data.get('uuid') or _uuid_of_row(data.get('document_id')))
    app = kitebase.utils.get_app()
    with access.system(), app.get_session() as session:
        before = _write_link(session, uuid, model, record_id, data.get('role'))
        title = session.query(app.models['Document'].title) \
            .filter(app.models['Document'].uuid == uuid).scalar()
        session.commit()
    record = label(model, record_id)
    role = (data.get('role') or '').strip()[:40] or None
    if before is _MISSING:
        message = _f('Linked to {record}.', record=record)
    elif before == role:
        message = _f('{title} was already linked to {record}.', title=title, record=record)
    elif role:
        message = _f('{title} was already linked to {record}: its role is now {role}.',
                     title=title, record=record, role=_(role))
    else:
        message = _f('{title} was already linked to {record}: it has no role now.',
                     title=title, record=record)
    return {'uuid': uuid, 'model': model, 'id': record_id, 'message': message,
            'already': before is not _MISSING}


def unlink(data: Dict[str, Any]) -> Dict[str, Any]:
    """Take the document `uuid` out of the record's fascicolo. The document
    stays where it is."""
    model, record_id = _record(data)
    _linkable(model)
    check_writable(model, record_id)
    uuid = _document(data.get('uuid'))
    app = kitebase.utils.get_app()
    Link = app.models['DocumentLink']
    with access.system(), app.get_session() as session:
        gone = (session.query(Link).filter(Link.document_uuid == uuid, Link.model == model,
                                           Link.record_id == record_id).delete())
        session.commit()
    return {'uuid': uuid, 'model': model, 'id': record_id, 'removed': gone}


def upload(data: Dict[str, Any], upload_file: Any, meta: Dict[str, Any]) -> Dict[str, Any]:
    """A file uploaded from the record: into `container` when the user names
    one, judged by the rules of the documents; into the table's `upload_to`
    otherwise, as the system's write. Then linked with `role`."""
    model, record_id = _record(data)
    opts = _linkable(model)
    check_writable(model, record_id)
    container = data.get('container') or None
    upload_to = opts.get('upload_to')
    if container is None and upload_to is None:
        raise Invalid(_f('Choose the container: {model} names none for its documents',
                         model=model))
    if container is None or container == upload_to:
        with access.system():
            doc = store.add_file(upload_to, upload_file, meta, judge=False)
    else:
        doc = store.add_file(container, upload_file, meta)
    app = kitebase.utils.get_app()
    with access.system(), app.get_session() as session:
        _write_link(session, doc['uuid'], model, record_id, data.get('role'))
        session.commit()
    return dict(doc, message=_f('{title} is in {container}, linked to {record}.',
                                title=doc['envelope'].get('title'),
                                container=doc['container_id'],
                                record=label(model, record_id)))


def of_document(uuid: Any) -> List[Dict[str, Any]]:
    """The records a document is linked to, those the user reads, named:
    what its card shows under "Linked to"."""
    app = kitebase.utils.get_app()
    Link = app.models['DocumentLink']
    uuid = _document(uuid)
    with access.system(), app.get_session() as session:
        links = (session.query(Link).filter(Link.document_uuid == uuid)
                 .order_by(Link.model, Link.id).all())
    out = []
    for item in links:
        name = label(item.model, item.record_id)
        if name is None:
            continue
        out.append({'model': item.model, 'id': item.record_id, 'label': name,
                    'role': item.role})
    return out


def check(session: Any, uuids: Iterable[str], problems: List[Dict[str, Any]]) -> None:
    """What the reindex reports of the links, and never repairs: a link to a
    document no envelope carries any more, or to a record no longer there."""
    app = kitebase.utils.get_app()
    Link = app.models['DocumentLink']
    present = set(uuids)
    by_model: Dict[str, List[Any]] = {}
    for item in session.query(Link):
        where = f'{item.model} {item.record_id}'
        if item.document_uuid not in present:
            problems.append({'path': where, 'code': 'link_no_document',
                             'detail': _f('linked to document {uuid}, which is no more on disk',
                                          uuid=item.document_uuid)})
        by_model.setdefault(item.model, []).append(item)
    for model, items in by_model.items():
        Model = app.models.get(model)
        if Model is None:
            continue
        key = inspect(Model).primary_key[0]
        for item in items:
            try:
                value = coerce_value(Model, key.key, item.record_id)
            except Exception:
                value = None
            if value is None or session.get(Model, value) is None:
                problems.append({'path': f'{model} {item.record_id}', 'code': 'link_no_record',
                                 'detail': _f('document {uuid} is linked to a record that is '
                                              'no more', uuid=item.document_uuid)})
