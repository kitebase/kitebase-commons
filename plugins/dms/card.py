"""What the screens of the documents ask and send: the dialogs that create,
the card of one document, the classification of many.

The card is a form with no model: it reads a document through its envelope
and saves through `store.update`, never through `db`. Its tags travel as the
widget of a RefSet keeps them, the keys of DocumentTag with the names typed
new beside them; the envelope gets names only. Everything is read as the
caller, so a tag outside what they see is not a tag they may set.
"""
from typing import Any, Dict, List, Tuple

import yaml

import kitebase.utils
from kitebase import access, media
from kitebase.errors import Conflict, Invalid, NotFound, Refusal
from kitebase.flow import form_view
from kitebase.i18n import _, _f
from tags.model import name_key

from dms import explore, pictures, store

# The most documents one classification rewrites: each is an envelope on disk
CLASSIFY_LIMIT = 200


def containers() -> List[Dict[str, Any]]:
    """The containers the caller reads, not only names: `Container.label`
    shows every label, a reserved container included."""
    if not access.can('Container.read'):
        return []
    app = kitebase.utils.get_app()
    Container = app.models['Container']
    with app.get_session() as session:
        rows = session.query(Container).order_by(Container.label).all()
        return [{'value': c.id, 'label': c.label or c.id} for c in rows
                if access.row_visible(session, Container, c.id)]


def _with_choices(view: Dict[str, Any], name: str, choices: List[Dict[str, Any]]) -> None:
    for section in view.get('layout') or []:
        for field in section.get('fields') or []:
            if field.get('name') == name:
                field['choices'] = choices


# ── Creating ──────────────────────────────────────────────────────────────────

KINDS = {
    'file': ('dms_file_form', 'Upload files'),
    'note': ('dms_note_form', 'New note'),
    'link': ('dms_link_form', 'New link'),
}


def new(kind: str, container: Any = None) -> Dict[str, Any]:
    """The dialog of a new document of `kind`, then its creation: a file is
    asked for after the dialog, and sent with what it said."""
    if kind not in KINDS:
        raise Invalid("'kind' is file, note or link")
    found = containers()
    if not found:
        raise Invalid(_('There is no container you can see: a manager creates one first'))
    view_id, title = KINDS[kind]
    view, values = form_view(view_id)
    _with_choices(view, 'container', found)
    known = {c['value'] for c in found}
    values['container'] = container if container in known else found[0]['value']
    if kind == 'file':
        accept = store.options(kitebase.utils.get_app())['accept']
        then = {'action': 'upload', 'op': 'dms_upload', 'multiple': True,
                'accept': [f'.{e}' for e in accept]}
    elif kind == 'note':
        # Written in its own page, opened once the note exists
        then = {'action': 'endpoint', 'op': 'dms_note_create', 'params': {'open': True}}
    else:
        then = {'action': 'endpoint', 'op': f'dms_{kind}_create'}
    return {'action': 'form', 'title': _(title), 'view': view, 'values': values, 'then': then}


def new_container() -> Dict[str, Any]:
    view, values = form_view('dms_container_form')
    return {'action': 'form', 'title': _('New container'), 'view': view, 'values': values,
            'then': {'action': 'endpoint', 'op': 'dms_container_create'}}


def readers_dialog(code: str) -> Dict[str, Any]:
    """Who sees a container: its readers ticked among the users."""
    current = store.readers(code)
    view, values = form_view('dms_readers_form')
    _with_choices(view, 'readers', store.users())
    values['readers'] = current['readers']
    return {'action': 'form', 'title': _f('Who sees {label}', label=current['label']),
            'view': view, 'values': values,
            'then': {'action': 'endpoint', 'op': 'dms_container_readers_set',
                     'params': {'id': code}}}


def readers_message(done: Dict[str, Any]) -> str:
    """What the box says once the readers are written: people by name."""
    names = {u['value']: u['label'] for u in store.users()}
    label = done.get('label') or done['id']
    if done['readers']:
        return _f('{label} is seen by {names} only.', label=label,
                  names=', '.join(names.get(n, n) for n in done['readers']))
    if done['restricted']:
        return _f('{label} has no readers: it stays reserved to the roles of the installation.',
                  label=label)
    return _f('{label} is open to whoever uses the documents.', label=label)


# ── Tags as the widget keeps them ─────────────────────────────────────────────

def tag_names(values: Any) -> List[str]:
    """Names for the envelope from a RefSet value: keys looked up, names kept."""
    if values is None:
        return []
    if not isinstance(values, list):
        raise Invalid("'tags' is a list")
    keys = [v for v in values if not isinstance(v, str)]
    found = {}
    if keys:
        rows = explore._query({'table': 'DocumentTag',
                               'select': ['DocumentTag.id', 'DocumentTag.name'],
                               'filters': {'conditions': [{'id': ['in', keys]}]}})
        found = {r[0]: r[1] for r in rows}
    out = []
    for value in values:
        if isinstance(value, str):
            out.append(value)
        elif value in found:
            out.append(found[value])
        else:
            raise Invalid(_f('No tag {id}', id=value))
    return store.clean_tags(out)


def tag_keys(names: List[str]) -> List[Any]:
    """The RefSet value of the names of an envelope: the key of each tag the
    caller sees, the name itself for one not in the index yet."""
    if not names:
        return []
    wanted = [name_key(n) for n in names]
    rows = explore._query({'table': 'DocumentTag',
                           'select': ['DocumentTag.id', 'DocumentTag.name_key'],
                           'filters': {'conditions': [{'name_key': ['in', wanted]}]}})
    found = {r[1]: r[0] for r in rows}
    return [found.get(key, name) for key, name in zip(wanted, names)]


# ── The card ──────────────────────────────────────────────────────────────────

def _opening(doc: Dict[str, Any]) -> Tuple[str, str]:
    """How the document opens: a link in its own tab, a note or a text file
    in its page (`url` is then the uuid), a file the browser shows safely in
    a tab, any other file saved (media serves it as an attachment)."""
    if doc['kind'] == 'link':
        return doc['url'], 'link'
    if doc['kind'] == 'note':
        return doc['uuid'], 'note'
    if doc.get('format') in store.TEXT_FORMATS:
        return doc['uuid'], 'text'
    return doc['url'], 'inline' if doc.get('mime') in media.INLINE_TYPES else 'download'


def uuid_of(row_id: Any) -> str:
    """The uuid of the row the caller sees by `row_id`."""
    rows = explore._query({'table': 'Document', 'select': ['Document.uuid'],
                           'filters': {'conditions': [{'id': row_id}]}}) if row_id is not None else []
    if not rows:
        raise NotFound(_f('No document {id}', id=row_id))
    return rows[0][0]


def card(uuid: str) -> Dict[str, Any]:
    doc = store.get(uuid)
    env = doc['envelope']
    url, how = _opening(doc)
    return {
        'uuid': doc['uuid'], 'kind': doc['kind'], 'container_id': doc['container_id'],
        'title': env.get('title'), 'type': env.get('type'), 'fields': env.get('fields') or {},
        'tags': tag_keys(env.get('tags') or []),
        'mime': doc.get('mime'), 'size': doc.get('size'),
        'original_name': env.get('original_name'), 'link': env.get('url'),
        # A text file opens in its page; `file` is the file itself, to look
        # at or to download
        'open': dict({'url': url, 'how': how}, **({'file': doc['url']} if how == 'text' else {})),
        'digest': doc['digest'],
        # What the tab of the records linked reads it from (dms.links)
        'links': doc['uuid'],
        'envelope': yaml.safe_dump(env, sort_keys=False, allow_unicode=True),
    }


def save(uuid: str, values: Dict[str, Any]) -> Dict[str, Any]:
    """The card saved: title, type and tags, if the envelope is still the one
    read (`digest`)."""
    # A stale reading is said first: its tags may be gone since
    if values.get('digest') and store.get(uuid)['digest'] != values['digest']:
        raise Conflict(_('The document changed since it was read: open it again'))
    changes = {'title': values.get('title'), 'type': values.get('type') or None,
               'tags': tag_names(values.get('tags'))}
    if 'fields' in values:
        changes['fields'] = values.get('fields') or {}
    store.update(uuid, changes, values.get('digest'))
    return card(uuid)


# ── Classifying many ──────────────────────────────────────────────────────────

def classify(ids: List[Any]) -> Dict[str, Any]:
    if not ids:
        raise Invalid(_('Tick the documents to classify first'))
    if len(ids) > CLASSIFY_LIMIT:
        raise Invalid(_f('At most {n} documents at a time', n=CLASSIFY_LIMIT))
    view, values = form_view('dms_classify_form')
    title = (_f('Classify {n} documents', n=len(ids)) if len(ids) > 1
             else _('Classify the document'))
    return {'action': 'form', 'title': title, 'view': view, 'values': values,
            'then': {'action': 'endpoint', 'op': 'dms_classify_apply', 'params': {'ids': ids}}}


def classify_apply(ids: List[Any], values: Dict[str, Any]) -> Dict[str, Any]:
    """Rewrite each envelope: the type when one is given, tags added and taken
    away. Each document is a write of its own: one that cannot be written is
    reported, the others go ahead."""
    if not ids or len(ids) > CLASSIFY_LIMIT:
        raise Invalid(_f('Between 1 and {n} documents at a time', n=CLASSIFY_LIMIT))
    add = tag_names(values.get('add'))
    remove = {name_key(n) for n in tag_names(values.get('remove'))}
    kind = values.get('type') or None
    rows = explore._query({'table': 'Document', 'select': ['Document.id', 'Document.uuid'],
                           'filters': {'conditions': [{'id': ['in', list(ids)]}]}})
    done, failed = [], []
    for row_id, uuid in rows:
        name = uuid
        try:
            doc = store.get(uuid)
            name = doc['envelope'].get('title') or uuid
            current = doc['envelope'].get('tags') or []
            tags = [t for t in current if name_key(t) not in remove] + add
            changes: Dict[str, Any] = {'tags': tags}
            if kind:
                changes['type'] = kind
            store.update(uuid, changes, doc['digest'])
            done.append(row_id)
        except Refusal as e:      # said per document, the others go ahead
            failed.append(f'{name}: {e}')
    message = _f('{n} documents classified.', n=len(done))
    out: Dict[str, Any] = {'message': message, 'touched': done}
    if failed:
        out['message'] += ' ' + _f('{n} could not be:', n=len(failed))
        out['detail'] = '\n'.join(failed)
    return out


# ── Notes ─────────────────────────────────────────────────────────────────────
#
# The page of a note edits its body only: the frontmatter is the envelope, and
# the card changes it. The text is rendered here, with no raw HTML and only
# the links markdown-it accepts, since a note written by one user is read by
# another.

NOTE_PAGE = 'dms_note'

_WEB = ('http://', 'https://')


def _renderer():
    from markdown_it import MarkdownIt
    md = MarkdownIt('commonmark', {'html': False}).enable('table')

    def link_open(self, tokens, idx, options, env):
        if (tokens[idx].attrGet('href') or '').lower().startswith(_WEB):
            tokens[idx].attrSet('target', '_blank')
            tokens[idx].attrSet('rel', 'noopener noreferrer')
        return self.renderToken(tokens, idx, options, env)

    md.add_render_rule('link_open', link_open)
    return md


def render(body: str) -> str:
    return _renderer().render(body or '')


def note(uuid: str) -> Dict[str, Any]:
    doc = store.get(uuid)
    if doc['kind'] != 'note':
        raise Invalid(_('This document is not a note'))
    body = doc.get('body') or ''
    found = pictures.addresses(doc['path'], body, pictures.visible)
    return {'uuid': doc['uuid'], 'title': doc['envelope'].get('title'),
            'container_id': doc['container_id'], 'body': body,
            'html': render(pictures.with_addresses(body, found)),
            'pictures': [{'src': src, 'url': url} for src, url in found.items()],
            'digest': doc['digest']}


def open_note(doc: Dict[str, Any]) -> Dict[str, Any]:
    """A note just created, opened in its page to be written."""
    return {'action': 'stack_push', 'panel': NOTE_PAGE, 'props': {'uuid': doc['uuid']}}


# ── Moving ────────────────────────────────────────────────────────────────────
#
# A move keeps the document, uuid and envelope, and changes who sees it: so it
# asks first when the container it goes to is seen by other people than the
# one it leaves.

MOVE_LIMIT = CLASSIFY_LIMIT


def move(ids: List[Any]) -> Dict[str, Any]:
    """The dialog of a move: where the ticked documents go."""
    if not ids:
        raise Invalid(_('Tick the documents to move first'))
    if len(ids) > MOVE_LIMIT:
        raise Invalid(_f('At most {n} documents at a time', n=MOVE_LIMIT))
    view, values = form_view('dms_move_form')
    _with_choices(view, 'container', containers())
    title = (_f('Move {n} documents', n=len(ids)) if len(ids) > 1 else _('Move the document'))
    return {'action': 'form', 'title': title, 'view': view, 'values': values,
            'then': {'action': 'endpoint', 'op': 'dms_move_apply', 'params': {'ids': ids}}}


def _audience(code: str) -> Tuple[bool, Tuple[str, ...]]:
    manifest = store.disk_of(kitebase.utils.get_app()).read_manifest(code)
    restricted = manifest['restricted'] or bool(manifest['readers'])
    return restricted, tuple(sorted(manifest['readers']))


def _audience_text(code: str, label: str) -> str:
    restricted, readers = _audience(code)
    if readers:
        names = {u['value']: u['label'] for u in store.users()}
        return _f('{label} is seen by {names} only.', label=label,
                  names=', '.join(names.get(n, n) for n in readers))
    if restricted:
        return _f('{label} is reserved to the roles of the installation.', label=label)
    return _f('{label} is open to whoever uses the documents.', label=label)


def move_apply(ids: List[Any], target: Any, confirmed: bool = False) -> Dict[str, Any]:
    """Move each document the caller reaches; each move is judged on its own
    (changed where it is, created where it goes). Asks first when the people
    who see them change."""
    if not ids or len(ids) > MOVE_LIMIT:
        raise Invalid(_f('Between 1 and {n} documents at a time', n=MOVE_LIMIT))
    known = {c['value']: c['label'] for c in containers()}
    if target not in known:
        raise NotFound(_f('No container {code}', code=target))
    rows = explore._query({'table': 'Document',
                           'select': ['Document.id', 'Document.uuid', 'Document.container_id',
                                      'Document.title'],
                           'filters': {'conditions': [{'id': ['in', list(ids)]}]}})
    leaving = [r for r in rows if r[2] != target]
    if not confirmed and any(_audience(r[2]) != _audience(target) for r in leaving):
        count = len(leaving)
        question = (_audience_text(target, known[target]) + ' ' +
                    (_f('Move {n} documents there?', n=count) if count > 1
                     else _('Move the document there?')))
        return {'action': 'endpoint', 'op': 'dms_move_apply', 'confirm': question,
                'params': {'ids': list(ids), 'container': target, 'confirmed': True}}
    done, failed = [], []
    for row_id, uuid, _container, title in leaving:
        try:
            store.move(uuid, target)
            done.append(row_id)
        except Refusal as e:      # said per document, the others go ahead
            failed.append(f'{title}: {e}')
    out: Dict[str, Any] = {'message': _f('{n} documents moved to {label}.', n=len(done),
                                         label=known[target]), 'touched': done}
    if failed:
        out['message'] += ' ' + _f('{n} could not be:', n=len(failed))
        out['detail'] = '\n'.join(failed)
    return out


# ── Searching by fields ───────────────────────────────────────────────────────
#
# The documents of one type whose fields hold what the dialog asks, all of it:
# a text field contains the words, any other kind equals the value. The index
# says which documents are of the type and which the caller sees; their
# envelopes say the rest, read one by one. Seconds on a large archive, and no
# table of values to keep in step.

SEARCH_LIMIT = 1000
RESULTS_PAGE = 'dms_search_results'


def search_dialog() -> Dict[str, Any]:
    view, values = form_view('dms_search_form')
    return {'action': 'form', 'title': _('Search by fields'), 'view': view, 'values': values,
            'then': {'action': 'endpoint', 'op': 'dms_search_apply'}}


def _matches(have: Dict[str, Any], wanted: Dict[str, Any], declared: Dict[str, Any]) -> bool:
    from dms import doctypes
    for code, want in wanted.items():
        value = have.get(code)
        if value in (None, ''):
            return False
        field = declared[code]
        if field['kind'] in ('String', 'Text'):
            if str(want).casefold() not in str(value).casefold():
                return False
            continue
        try:
            if doctypes._read(field, value) != want:
                return False
        except ValueError:
            return False
    return True


def search(type_code: Any, values: Any) -> Dict[str, Any]:
    """The documents of `type_code` whose fields match `values`, as a page of results."""
    from dms import doctypes
    types = doctypes.catalog()
    if type_code not in types:
        raise Invalid(_('Choose the type of the documents to search'))
    declared = {f['code']: f for f in types[type_code]['fields']}
    wanted = {k: v for k, v in doctypes.clean_fields(type_code, values or {}).items()
              if k in declared}
    rows = explore._query({'table': 'Document', 'select': ['Document.id', 'Document.path'],
                           'filters': {'conditions': [{'type': type_code}]}})
    disk = store.disk_of(kitebase.utils.get_app())
    found = []
    for row_id, path in rows:
        try:
            envelope = disk.read(path)
        except Exception:      # a document gone from the disk: the rebuild says it
            continue
        fields = envelope.get('fields') if isinstance(envelope.get('fields'), dict) else {}
        if _matches(fields, wanted, declared):
            found.append(row_id)
            if len(found) > SEARCH_LIMIT:
                raise Invalid(_f('More than {n} documents match: ask for more fields',
                                 n=SEARCH_LIMIT))
    label = types[type_code]['label']
    if not found:
        return {'message': _f('No {label} matches, among {n} read.', label=label, n=len(rows))}
    return {'action': 'stack_push', 'panel': RESULTS_PAGE,
            'props': {'filter': {'conditions': [{'id': ['in', found]}]}}}
