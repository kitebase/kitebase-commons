"""The posts: what a reader is given, and the command that publishes one.

A container is a blog when its manifest says `blog: true`, and a post is a note of it.
Its envelope says, among the `fields`:

    published   the day it comes out: none is a draft, one to come is waited for
    slug        the last part of its address, of one post in its blog, which a change of
                title leaves alone
    cover       the uuid of a picture of the same container
    author, summary

A reader holds `blog.read` and nothing on the documents: what they get is read here,
for the system, and is only what is out. So no page can show a draft by mistake.
"""
import datetime
import logging
import re
import unicodedata
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import selectinload

import kitebase.context
import kitebase.utils
from kitebase import access, apptime
from kitebase.endpoints import endpoint
from kitebase.errors import Invalid
from kitebase.flow import form_view
from kitebase.i18n import _, _f
from tags.model import name_key

from dms import card, disk, explore, pictures, store

SLUG = re.compile(r'^[a-z0-9]+(-[a-z0-9]+)*$')
SLUG_MAX = 120

log = logging.getLogger(__name__)


def slug_from(title: Any) -> str:
    """An address from a title: plain letters and digits, words joined by `-`."""
    text = unicodedata.normalize('NFKD', str(title or '')).encode('ascii', 'ignore').decode('ascii')
    return '-'.join(re.findall(r'[a-z0-9]+', text.lower()))[:SLUG_MAX].strip('-')


# ── Reading ───────────────────────────────────────────────────────────────────

def _blogs(session: Any) -> Dict[str, str]:
    """The containers that are a blog, with their labels."""
    Container = kitebase.utils.get_app().models['Container']
    return {c.id: c.label for c in session.query(Container)
            .filter(Container.blog.is_(True)).order_by(Container.label)}


def _out(session: Any, blog: Any = None) -> List[Dict[str, Any]]:
    """The posts that are out, of a blog or of all, the last first: their rows, as the
    system sees them, with the names of their tags."""
    blogs = _blogs(session)
    if not blogs:       # before the first post: a page already written shows nothing yet
        return []
    if blog is not None:
        if blog not in blogs:
            raise Invalid(_f('No blog {blog} (there are: {blogs})', blog=blog, blogs=', '.join(blogs) or '-'))
        blogs = {blog: blogs[blog]}
    Document = kitebase.utils.get_app().models['Document']
    query = session.query(Document).filter(
        Document.container_id.in_(list(blogs)), Document.kind == 'note',
        Document.published <= apptime.today()).options(selectinload(Document.tags))
    return [{'blog': d.container_id, 'blog_label': blogs[d.container_id], 'title': d.title,
             'path': d.path, 'published': d.published, 'tags': sorted(t.name for t in d.tags),
             # One written on disk by hand may say the day alone
             'slug': d.slug or slug_from(d.title)}
            for d in query.order_by(Document.published.desc(), Document.id.desc())]


def _under(row: Dict[str, Any], tag: str) -> bool:
    """Whether a post has a tag, said by its name or by its address, or one under it."""
    key = name_key(tag)
    return any(name_key(name) == key or name_key(name).startswith(key + '/')
               or slug_from(name) == tag for name in row['tags'])


def _named(rows: List[Dict[str, Any]], address: Any) -> List[Dict[str, Any]]:
    """The posts of an address, `slug` or `blog/slug`: one, or none."""
    return [r for r in rows if str(address) in (r['slug'], f"{r['blog']}/{r['slug']}")][:1]


def _related(rows: List[Dict[str, Any]], address: Any) -> List[Dict[str, Any]]:
    """The posts that share a tag with one, those that share more of them first."""
    found = _named(rows, address)
    if not found:
        return []
    tags = set(found[0]['tags'])
    others = [(len(tags & set(r['tags'])), r) for r in rows if r is not found[0]]
    return [r for shared, r in sorted(others, key=lambda o: -o[0]) if shared]


def _picture(session: Any, container: str, uuid: Any, variants: Dict[str, str]) -> Dict[str, Optional[str]]:
    """The URLs of a cover, `cover` and one for each of `variants`; None without one."""
    names = {'cover': None, **{k: v for k, v in variants.items() if k != 'body'}}
    Document = kitebase.utils.get_app().models['Document']
    found = session.query(Document).filter(
        Document.uuid == str(uuid), Document.container_id == container,
        Document.mime.startswith('image/')).first() if uuid else None
    if found is None:
        return {name: None for name in names}
    media = kitebase.utils.get_app().media
    ref = f'{store.ROOT}:{found.path}'
    return {name: media.url(ref, variant) if variant else media.url(ref)
            for name, variant in names.items()}


def _post(session: Any, row: Dict[str, Any], variants: Dict[str, str],
          body: bool = False) -> Dict[str, Any]:
    files = store.disk_of(kitebase.utils.get_app())
    try:
        envelope = files.read(row['path']) or {}
        text = files.read_body(row['path']) if body else None
    except (disk.DiskError, OSError) as e:
        log.warning('blog: %s is not on disk (%s): run the reindex', row['path'], e)
        envelope, text = {}, ''
    fields = envelope.get('fields') or {}
    post = {'blog': row['blog'], 'blog_label': row['blog_label'], 'slug': row['slug'],
            'title': row['title'], 'published': row['published'],
            'author': fields.get('author'), 'summary': fields.get('summary'),
            'tags': row['tags'],
            **_picture(session, row['blog'], fields.get('cover'), variants)}
    if body:
        # The pictures of the text, which its reader sees because the post is out
        def images(paths: List[str]) -> List[str]:
            Document = kitebase.utils.get_app().models['Document']
            return [path for path, in session.query(Document.path).filter(
                Document.path.in_(paths), Document.mime.startswith('image/'))]

        found = pictures.addresses(row['path'], text or '', images, variants.get('body') or '')
        post['body'] = pictures.with_addresses(text or '', found)
    return post


def _variants(data: Dict[str, Any]) -> Dict[str, str]:
    variants = data.get('variants') or {}
    if not isinstance(variants, dict):
        raise Invalid("'variants' is a mapping of output names to media variants")
    return variants


@endpoint('blog_posts', access='blog.read')
def blog_posts(data):
    """The posts that are out, the last first, as {records, total}.

    `blog` is the code of a container that is one; without it, the posts of all. `tag`
    takes those under a tag, said by its name or by its address (`blog_tags`); `related`
    those that share a tag with the post of an address, the closest first; `posts` the
    ones of a list of addresses, in its order, and one that is not out is left out; `last`
    the first so many of what is found. An address is `slug` or `blog/slug`. `variants`
    gives the cover the size of a media variant: {cover: medium}. `offset` and `limit`
    turn the pages. A post says its blog, blog_label, slug, title, published, author,
    summary, tags and cover."""
    wanted, last = data.get('posts'), data.get('last')
    if wanted is not None and not isinstance(wanted, list):
        raise Invalid("'posts' is a list of addresses")
    if last is not None and (isinstance(last, bool) or not isinstance(last, int) or last < 1):
        raise Invalid("'last' is a number of posts")
    variants = _variants(data)
    with access.system(), kitebase.utils.get_app().get_session() as session:
        rows = _out(session, data.get('blog'))
        if data.get('related'):
            rows = _related(rows, data['related'])
        if data.get('tag'):
            rows = [row for row in rows if _under(row, str(data['tag']))]
        if wanted is not None:
            rows = [row for address in wanted for row in _named(rows, address)]
        rows = rows[:last] if last else rows
        offset, limit = int(data.get('offset') or 0), data.get('limit')
        page = rows[offset:offset + int(limit)] if limit else rows[offset:]
        return {'status': 'success', 'data': {
            'records': [_post(session, row, variants) for row in page], 'total': len(rows)}}


@endpoint('blog_tags', access='blog.read')
def blog_tags(data):
    """The tags of the posts that are out, by label: what a blog has to say its categories.

    `blog` as in `blog_posts`; `post` takes those of one post, by its address; `slug` the
    one of that address, which is what its page asks for. Each says the `blog` asked, its `slug`, the `tag`
    as it is written, a `label`, the last piece of it, and how many `posts` it has."""
    with access.system(), kitebase.utils.get_app().get_session() as session:
        rows = _out(session, data.get('blog'))
    names = {name for row in (_named(rows, data['post']) if data.get('post') else rows)
             for name in row['tags']}
    tags = [{'blog': data.get('blog'), 'slug': slug_from(name), 'tag': name, 'label': name.split('/')[-1],
             'posts': sum(_under(row, name) for row in rows)} for name in names]
    if data.get('slug') is not None:
        tags = [t for t in tags if t['slug'] == str(data['slug'])]
    return {'status': 'success', 'data': sorted(tags, key=lambda t: (t['label'].lower(), t['tag']))}


@endpoint('blog_post', access='blog.read')
def blog_post(data):
    """One post by its address, `slug`, in its `blog`, which may be left unsaid when there
    is one only; with its text in `body`, in markdown: a list of one, or of none when
    there is no such post or it is not out. `variants` as in `blog_posts`, and `body` is
    the size of the pictures in the text: {cover: large, body: large}."""
    variants = _variants(data)
    with access.system(), kitebase.utils.get_app().get_session() as session:
        if data.get('blog') is None and len(_blogs(session)) > 1:
            raise Invalid(_("There is more than one blog: 'blog' says which"))
        rows = [row for row in _out(session, data.get('blog')) if row['slug'] == str(data.get('slug') or '')]
        return {'status': 'success', 'data': [
            _post(session, row, variants, body=True) for row in rows[:1]]}


# ── Writing ───────────────────────────────────────────────────────────────────

def _writable() -> List[Dict[str, Any]]:
    """The blogs whoever is asking sees, as choices."""
    with access.system(), kitebase.utils.get_app().get_session() as session:
        blogs = _blogs(session)
    return [c for c in card.containers() if c['value'] in blogs]


@endpoint('blog_container', access='dms.share')
def blog_container(data):
    """Make the container `id` a blog, or no longer one: `blog` is true or false."""
    on = data.get('blog') is not False
    done = store.mark_container(str(data.get('id') or ''), 'blog', True if on else None)
    message = _f('{label} is a blog.', label=done['label']) if on \
        else _f('{label} is no longer a blog: its posts are not on the site.', label=done['label'])
    return {'status': 'success', 'data': {'message': message, 'touched': [done['id']]}}


@endpoint('blog_new', access='Document.create')
def blog_new(data):
    """The dialog of a new post, or of new pictures: `kind` is note or file. With no blog
    yet a container Blog is made, by whoever may make one."""
    blogs = _writable()
    if not blogs:
        if not (access.can('Container.create') and access.can('dms.share')):
            raise Invalid(_('There is no blog you can see: ask who manages the documents'))
        if 'blog' in {c['value'] for c in card.containers()}:
            raise Invalid(_('No container is a blog: say which one is, in the list of the containers'))
        store.create_container('blog', 'Blog')
        store.mark_container('blog', 'blog', True)
        blogs = [{'value': 'blog', 'label': 'Blog'}]
    # Which of them is asked, never guessed: a post in the wrong one would be out there
    only = blogs[0]['value'] if len(blogs) == 1 else None
    if data.get('kind') == 'file':
        step = card.new('file', only)
        card._with_choices(step['view'], 'container', blogs)
        step['values']['container'] = only
        return {'status': 'success', 'data': step}
    view, values = form_view('blog_new_form')
    params: Dict[str, Any] = {'open': True}
    if only:
        params['container'] = only
        section = view['layout'][0]
        section['fields'] = [f for f in section['fields'] if f['name'] != 'container']
    else:
        card._with_choices(view, 'container', blogs)
    return {'status': 'success', 'data': {
        'action': 'form', 'title': _('New post'), 'view': view, 'values': values,
        'then': {'action': 'endpoint', 'op': 'dms_note_create', 'params': params}}}


# ── Publishing ────────────────────────────────────────────────────────────────

def _note(data: Dict[str, Any]) -> Dict[str, Any]:
    if data.get('id') is None:
        raise Invalid(_('Select a post first'))
    doc = store.get(card.uuid_of(data['id']))
    if doc['kind'] != 'note' or doc['container_id'] not in {b['value'] for b in _writable()}:
        raise Invalid(_('A post is a note of a container that is a blog'))
    return doc


def _pictures(container: str) -> List[Dict[str, Any]]:
    found = explore.documents(container=container, kind='file')['records']
    return [{'value': d['uuid'], 'label': d['title']} for d in found
            if (d['mime'] or '').startswith('image/')]


def _writer() -> Optional[str]:
    """The name of whoever is publishing."""
    app = kitebase.utils.get_app()
    with access.system(), app.get_session() as session:
        user = session.get(app.models['User'], kitebase.context.current().get('id'))
        return getattr(user, 'name', None)


@endpoint('blog_publish', access='Document.update')
def blog_publish(data):
    """The dialog that publishes the post of the row `id`: today, at an address made
    from its title, unless it says something already."""
    doc = _note(data)
    fields = doc['envelope'].get('fields') or {}
    view, values = form_view('blog_publish_form')
    covers = _pictures(doc['container_id'])
    card._with_choices(view, 'cover', covers)
    values.update({k: fields.get(k) for k in ('author', 'summary')})
    values['published'] = str(fields.get('published') or apptime.today())[:10]
    values['slug'] = fields.get('slug') or slug_from(doc['envelope'].get('title'))
    values['author'] = values['author'] or _writer()
    values['cover'] = fields.get('cover') if fields.get('cover') in {p['value'] for p in covers} else None
    return {'status': 'success', 'data': {
        'action': 'form', 'title': _f('Publish {title}', title=doc['envelope'].get('title')),
        'view': view, 'values': values,
        'then': {'action': 'endpoint', 'op': 'blog_publish_apply',
                 'params': {'id': data['id'], 'digest': doc['digest']}}}}


@endpoint('blog_publish_apply', access='Document.update')
def blog_publish_apply(data):
    """Write in the post of the row `id` what the dialog said: `published`, `slug`,
    `author`, `cover`, `summary`. Without a day it is a draft, which keeps its address."""
    doc = _note(data)
    title = doc['envelope'].get('title')
    slug = str(data.get('slug') or '').strip() or slug_from(title)
    if not SLUG.match(slug) or len(slug) > SLUG_MAX:
        raise Invalid(_('An address is made of lower case letters and digits, with - between the words'))
    app = kitebase.utils.get_app()
    Document = app.models['Document']
    with access.system(), app.get_session() as session:
        taken = session.query(Document).filter(
            Document.container_id == doc['container_id'], Document.slug == slug,
            Document.uuid != doc['uuid']).first()
        if taken is not None:
            raise Invalid(_f('The address {slug} is of another post: {title}',
                             slug=slug, title=taken.title))
    day = None
    if data.get('published'):
        try:
            day = datetime.date.fromisoformat(str(data['published'])[:10])
        except ValueError:
            raise Invalid(_('The day is a date (yyyy-mm-dd)'))
    cover = data.get('cover') or None
    if cover and cover not in {p['value'] for p in _pictures(doc['container_id'])}:
        raise Invalid(_('The cover is a picture of the same container'))

    said = {'published': day, 'slug': slug, 'cover': cover,
            **{k: str(data.get(k) or '').strip() for k in ('author', 'summary')}}
    fields = {**(doc['envelope'].get('fields') or {}), **said}
    store.update(doc['uuid'], {'fields': {k: v for k, v in fields.items() if v not in (None, '')}},
                 data.get('digest'))
    if day is None:
        message = _f('{title} is a draft.', title=title)
    elif day > apptime.today():
        message = _f('{title} comes out on {day}.', title=title, day=day.isoformat())
    else:
        message = _f('{title} is published.', title=title)
    return {'status': 'success', 'data': {'message': message, 'touched': [data['id']]}}
