"""
The site of the application, mounted where `website: base` says (kitebase.web).

A page is rendered for the anonymous visitor: a context holding the role
`website.visitor`, which the application grants what a stranger may read. The
data a page shows comes through the dispatcher (app.call), under that context.

A page is `<base>/<name>`, built by engine.Site from the site folder; the files
under `<base>/_assets/` come from `<folder>/assets/`, the compiled CSS among them;
`<base>/_widgets/<type>.js` is the script of a widget, `<base>/_form/<name>` what
answers a form (forms.py), `<base>/<name>/feed.xml` the feed of a page (feed.py), and `robots.txt` and
`sitemap.xml` what a search engine asks first (search.py).

Whoever logs in (`website: login:`) is a row of the application's frontend
table, never a user of the staff: the browser keeps a signed cookie, not a
token for the dispatcher, and the pages read as `<prefix>:<username>` with the
roles the section gives, plus the visitor's. The row is read again at every
request, so an account switched off is out at the next page. A POST from a
page of another site is refused (its Origin is not this host), but to a form that lists it.

With `website: sites: <folder>` there are many: each folder in it that holds a
site.yaml is one, mounted at `<base>/<its name>`. `choose` says which one the code
under it is about, and `options` answers for that one.
"""
import logging
import mimetypes
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
from html import escape
from urllib.parse import quote, urlsplit
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

import kitebase.access
import kitebase.context
import kitebase.transforms
import kitebase.utils
from kitebase.clientui import client_settings
from kitebase.diagnostics import make_issue
from kitebase.errors import NotFound
from kitebase.sections import register_section
from kitebase.web import WebReply, WebRequest, register_web, set_cookie, sign, unsign

from website.engine import (LoginRequired, PageNotFound, Site, SiteError, SourceRefused,
                            _read, load_widgets)
from website import feed, forms, search
from website.themes import Theme, load_themes
from website.words import say

log = logging.getLogger('kitebase')

ASSETS = '_assets/'
VISITOR_ROLE = 'website.visitor'
SCRIPTS = '_widgets/'
FORMS = '_form/'
SESSION = 'kitebase_site'                   # the cookie of whoever has logged in
LOGIN_PAGE = 'login'


# The site being answered or written, when the application has many
_CHOSEN: ContextVar[Optional[str]] = ContextVar('website_site', default=None)


def section(app: Any) -> Dict[str, Any]:
    """The `website:` section of the application's config.yaml, as it is written."""
    return (getattr(app.plugins, 'config', None) or {}).get('website') or {}


def sites_of(app: Any) -> Optional[Dict[str, Path]]:
    """The sites in the folder `sites:`, by name; None when the application has one site."""
    where = section(app).get('sites')
    if not where:
        return None
    return {f.parent.name: f.parent for f in sorted(app.plugins.resolve_path(where).glob('*/site.yaml'))}


@contextmanager
def choose(app: Any, name: Optional[str]) -> Iterator[None]:
    """What runs under it is about the site `name`; None where there is one site only."""
    sites = sites_of(app)
    if sites is None and name is not None:
        raise SiteError(f"no site '{name}': there is one only, without `website: sites:` in config.yaml")
    if sites is not None and name not in sites:
        raise SiteError(f"{f'no site {name!r}' if name else 'which site?'} "
                        f"({', '.join(sites) or 'there are none yet: a site is a folder with a site.yaml'})")
    token = _CHOSEN.set(name)
    try:
        yield
    finally:
        _CHOSEN.reset(token)


def _one_of_many(app: Any, found: Dict[str, Any]) -> Dict[str, Any]:
    """The section as it would be written for the chosen site alone: its folder and
    its name in the addresses, and the `url:` of its site.yaml, whence its forms come."""
    name = _CHOSEN.get()
    folder = (sites_of(app) or {}).get(name or '')
    if folder is None:
        raise SiteError('which site? website.routes.choose(app, name) says it')
    url = str((_read(folder / 'site.yaml', 'site.yaml') or {}).get('url') or '')
    sent = found.get('forms') or {}
    at = str(sent.get('url') or '').rstrip('/')
    return {'base': f"{found.get('base') or ''}/{name}", 'folder': folder, 'url': url,
            'forms': {'url': at and f'{at}/{name}',
                      'origins': ['/'.join(url.split('/')[:3])] * bool(url) + list(sent.get('origins') or [])}}


def options(app: Any) -> Dict[str, Any]:
    """The `website:` section of the application's config.yaml, with its defaults."""
    found = section(app)
    if found.get('sites'):
        found = _one_of_many(app, found)
    login = found.get('login')
    if login:
        login = {'username_field': 'username', 'password_field': 'password',
                 'active_field': 'is_active', 'roles': [], 'context': {}, 'days': 14,
                 'secure': False, **login}
        for key in ('table', 'prefix'):
            if not login.get(key):
                raise SiteError(f"website.login.{key}: required, as in "
                                f"login: {{table: Member, prefix: member, roles: [shop.member]}}")
    sent = found.get('forms') or {}
    url = str(found.get('url') or '').rstrip('/')
    if url and not url.startswith(('http://', 'https://')):
        raise SiteError(f"website.url: the whole address of the site, as https://example.com, not {url}")
    return {'base': found.get('base'), 'login': login or None, 'url': url,
            # Where the forms of an exported site are sent, and the sites they come from.
            'forms': {'url': str(sent.get('url') or '').rstrip('/'),
                      'origins': [str(o).rstrip('/') for o in sent.get('origins') or []]},
            'folder': app.plugins.resolve_path(found.get('folder') or 'site')}


def plugin_folders(app: Any, name: str) -> List[Tuple[str, Path]]:
    """(plugin, folder) for each plugin with a `<name>/` folder, in plugin order."""
    pm = app.plugins
    return [(p, pm.plugins[p].plugin_dir / name) for p in pm.sorted
            if (pm.plugins[p].plugin_dir / name).is_dir()]


def widget_folders(app: Any) -> List[Tuple[str, Path]]:
    """The widgets of the plugins, then the site's own (`<folder>/widgets/`)."""
    own = options(app)['folder'] / 'widgets'
    return plugin_folders(app, 'widgets') + ([('site', own)] if own.is_dir() else [])


def themes_of(app: Any) -> Dict[str, Theme]:
    """The themes of the site and of the plugins, the site's own first."""
    folders = [options(app)['folder'] / 'themes'] + \
        [folder for _, folder in reversed(plugin_folders(app, 'themes'))]
    return load_themes([f for f in folders if f.is_dir()], load_widgets(widget_folders(app)))


def build_site(app: Any, base: str, api: str, static: bool = False, address: Optional[str] = None) -> Site:
    """The site of this application mounted at `base`, with the API at `api`; published at
    `address`, the one of config.yaml unless it is said."""
    opts = options(app)
    own = opts['folder']

    def folders(name: str) -> List[Path]:
        """Those of the plugins, the site's own before them."""
        found = [own / name] + [folder for _, folder in reversed(plugin_folders(app, name))]
        return [f for f in found if f.is_dir()]

    return Site(own, load_widgets(widget_folders(app)), folders('templates'), base,
                folders('icons'), fetch, dict(plugin_folders(app, 'templates')), api,
                [folder for _, folder in reversed(plugin_folders(app, 'pages'))],
                allowed, viewer, bool(opts['login']) and not static, ask,
                {name: {'defaults': theme.defaults, 'frame': theme.frame, 'rhythm': theme.rhythm}
                 for name, theme in themes_of(app).items()}, static,
                opts['forms']['url'] if static else None, opts['url'] if address is None else address)


_SITES: Dict[Tuple[int, Optional[str]], Site] = {}


def site_of(app: Any, api: str = '') -> Site:
    """The site of this application, built once: its widgets are read at startup.
    `api` is where the API is mounted, as the request says."""
    key = (id(app), _CHOSEN.get())
    site = _SITES.get(key)
    if site is None:
        site = _SITES[key] = build_site(app, options(app)['base'] or '', api)
    return site


def visitor() -> Dict[str, Any]:
    """The context of whoever looks at the site without logging in."""
    return {'username': 'anonymous', 'roles': [VISITOR_ROLE]}


def _row(login: Dict[str, Any], username: str) -> Any:
    """The active row of the frontend table with this username, or None."""
    row = kitebase.utils.seek(login['table'], {login['username_field']: username})
    if row is None or not getattr(row, login['active_field'], True):
        return None
    return row


def member(login: Dict[str, Any], row: Any) -> Dict[str, Any]:
    """The context of a row of the frontend table: its qualified name, the roles of
    the population and the visitor's, the fields `context:` names."""
    ctx = {key: getattr(row, column) for key, column in login['context'].items()}
    return {**ctx, 'username': f"{login['prefix']}:{getattr(row, login['username_field'])}",
            'roles': [*login['roles'], VISITOR_ROLE], 'website_member': True}


def who(app: Any, request: WebRequest) -> Dict[str, Any]:
    """The context the pages are read with: the member of the cookie, or the visitor."""
    login = options(app)['login']
    if login:
        username = unsign(request.cookies.get(SESSION), 'website.session', login['days'] * 86400)
        row = _row(login, username) if username else None
        if row is not None:
            return member(login, row)
    return visitor()


def allowed(access: str) -> bool:
    ctx = kitebase.context.current() or {}
    if access == '$user':
        return bool(ctx.get('website_member'))
    if access == '$anonymous':
        return not ctx.get('website_member')
    return kitebase.access.can(access)


def viewer() -> Optional[Dict[str, Any]]:
    ctx = kitebase.context.current() or {}
    return ctx if ctx.get('website_member') else None


def _answered(what: str, reply: Dict[str, Any]) -> bool:
    """Whether a reply holds data: a 403 or 404 is nothing to show, a 400 a
    refusal of what was asked, any other error the site's."""
    if reply.get('status') == 'success':
        return True
    if reply.get('code') in (403, 404):
        log.warning("website: %s answered %s (%s): nothing to show",
                    what, reply.get('code'), reply.get('message'))
        return False
    refused = SourceRefused if reply.get('code') == 400 else SiteError
    raise refused(f"{what}: {reply.get('message')}")


def ask(endpoint: str, params: Dict[str, Any]) -> Any:
    """What a widget's endpoint answers, through the dispatcher's door; None if refused."""
    reply = kitebase.utils.get_app().call(endpoint, params)
    return reply.get('data') if _answered(f'endpoint {endpoint}', reply) else None


def fetch(source: Dict[str, Any], offset: int,
          limit: Optional[int]) -> Optional[Tuple[List[Dict[str, Any]], int]]:
    """The rows of a source and their total, read as the current context may; None if refused.

    Both kinds go through the dispatcher's door (app.call), with its access
    check: a query as the endpoint `query`, an endpoint by its name. An
    endpoint answers with rows (all of them, cut here to the page), one
    record, or {records, total} when it turns the pages itself.
    """
    app = kitebase.utils.get_app()
    if 'query' in source:
        what = f"query on {source['query'].get('table')}"
        query = {**source['query'], 'limit': limit, 'offset': offset} if limit else source['query']
        reply = app.call('query', {'format': 'records', 'query': query, 'count': True,
                                   'variants': source.get('variants') or {}})
    else:
        what = f"endpoint {source['endpoint']}"
        reply = app.call(source['endpoint'], {**source['params'], 'offset': offset, 'limit': limit})
    if not _answered(what, reply):
        return None
    data = reply.get('data')
    if isinstance(data, dict) and 'records' in data:
        return data['records'], data.get('total', len(data['records']))
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        raise SiteError(f"{what}: answers with rows, one record or {{records, total}}")
    return (data[offset:offset + limit] if limit else data[offset:]), len(data)


def asset(site: Site, path: str) -> WebReply:
    root = (site.root / 'assets').resolve()
    target = (root / path).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise NotFound(f'No file {path}')
    kind = mimetypes.guess_type(target.name)[0] or 'application/octet-stream'
    return WebReply(target.read_bytes(), content_type=kind, headers={'Cache-Control': 'no-cache'})


def _same_origin(request: WebRequest) -> bool:
    """A POST from this host's pages: a browser names the page's origin, and a
    form on another site cannot pass for one of ours."""
    origin = request.headers.get('origin')
    return not origin or urlsplit(origin).netloc == request.headers.get('host')


def _back(site: Site, target: Optional[str]) -> str:
    """Where to go after logging in: a page of this site, never another address."""
    if not target or not target.startswith('/') or target.startswith('//') or '\\' in target:
        return site.url('')
    return target


def _redirect(location: str, *cookies: str) -> WebReply:
    return WebReply('', 303, headers={'Location': location}, cookies=list(cookies))


def log_in(app: Any, site: Site, request: WebRequest) -> WebReply:
    login = options(app)['login']
    form = request.form
    row = _row(login, form.get('username', '').strip())
    stored = getattr(row, login['password_field'], None) if row is not None else None
    if row is None or not kitebase.transforms.verify_password(form.get('password', ''), stored):
        log.warning("website: login refused for %r", form.get('username', ''))
        back = quote(form.get('next') or '', safe='/')
        return _redirect(site.url(f'{LOGIN_PAGE}?error=1&next={back}'))
    cookie = set_cookie(SESSION, sign(getattr(row, login['username_field']), 'website.session'),
                        max_age=login['days'] * 86400, path=site.url(''), secure=login['secure'])
    return _redirect(_back(site, form.get('next')), cookie)


def handle(app: Any, request: WebRequest) -> WebReply:
    sites = sites_of(app)
    if sites is None:
        return _answer(app, request)
    name, _, path = request.path.partition('/')
    if name not in sites:
        raise NotFound(f'No site {name}')
    try:
        with choose(app, name):
            return _answer(app, replace(request, path=path))
    except SiteError as e:      # its site.yaml cannot be read
        return _mistake(e)


def _mistake(e: SiteError) -> WebReply:
    """The site author's mistake, said where it is: the page to fix and the field."""
    return WebReply(f'<!doctype html><meta charset="utf-8"><title>Site error</title>'
                    f'<h1>The page could not be built</h1><pre>{escape(str(e))}</pre>', 500)


def _answer(app: Any, request: WebRequest) -> WebReply:
    site = site_of(app, request.api)
    login = options(app)['login']
    if request.path.startswith(FORMS):
        try:
            with kitebase.context.use(who(app, request)):
                lang = request.query.get('lang') or ''
                said = {**site.config(lang), **({'lang': lang} if lang else {})}
                return forms.answer(site.root, request.path[len(FORMS):], request,
                                    options(app)['forms']['origins'],
                                    lambda text: say(text, said.get('lang'), said.get('words')))
        except PageNotFound as e:
            raise NotFound(str(e)) from e
    if request.method == 'POST':
        if not _same_origin(request):
            return WebReply('A form from another site', 403, content_type='text/plain')
        if login and request.path == '_login':
            return log_in(app, site, request)
        if login and request.path == '_logout':
            return _redirect(site.url(''), set_cookie(SESSION, '', max_age=0, path=site.url(''),
                                                      secure=login['secure']))
        raise NotFound(f'No form {request.path}')
    if request.path.startswith(ASSETS):
        return asset(site, request.path[len(ASSETS):])
    if request.path.startswith(SCRIPTS) and request.path.endswith('.js'):
        script = site.script(request.path[len(SCRIPTS):-len('.js')])
        if script is None:
            raise NotFound(f'No script {request.path}')
        return WebReply(script.read_bytes(), content_type='text/javascript; charset=utf-8',
                        headers={'Cache-Control': 'no-cache'})
    if request.path == search.ROBOTS and not site.base:
        return WebReply(search.robots(site), content_type='text/plain; charset=utf-8')
    if request.path == search.SITEMAP and site.address:
        with kitebase.context.use(visitor()):
            found = search.live_sitemap(site.root, lambda: build_site(app, site.base, site.api))
        return WebReply(found, content_type='application/xml; charset=utf-8')
    headers = {'Cache-Control': 'private, no-store'} if login else {}
    page, _, last = request.path.rpartition('/')
    try:
        with kitebase.context.use(who(app, request)):
            if last == feed.FILE:
                return WebReply(site.feed(page), content_type='application/rss+xml; charset=utf-8',
                                headers=headers)
            return WebReply(site.render(request.path, request.query), headers=headers)
    except LoginRequired:
        asked = site.url(request.path) + ('?' + '&'.join(f'{k}={quote(v)}' for k, v in
                                                          request.query.items()) if request.query else '')
        return _redirect(site.url(f"{LOGIN_PAGE}?next={quote(asked, safe='/')}"))
    except PageNotFound as e:
        raise NotFound(str(e)) from e
    except SiteError as e:
        return _mistake(e)


def check(app: Any) -> List[Dict[str, Any]]:
    """What `kitebase check` says of the site: a site with no access control shows
    any row its pages ask for, and one at the root hides a client mounted there."""
    base = section(app).get('base')
    if base is None:
        return []
    issues = []
    sites = sites_of(app)
    if sites == {}:
        issues.append(make_issue(
            'warning', 'website-no-sites', 'website.sites',
            f"no site in '{section(app)['sites']}': each is a folder with a site.yaml", 'website'))
    if sites is not None and section(app).get('login'):
        issues.append(make_issue(
            'warning', 'website-sites-login', 'website.login',
            'nobody logs in where there are many sites: one with a login wants its own application',
            'website'))
    with kitebase.context.use(visitor()):
        # Nobody declares this permission: whoever holds it holds them all.
        unguarded = kitebase.access.can('website.unguarded')
    if unguarded:
        issues.append(make_issue(
            'warning', 'website-open', 'website',
            'there is no access control: the pages read every row they ask for, whoever is '
            'looking; add the plugin acl, and grant website.visitor what a stranger may read',
            'website'))
    if base == '' and client_settings(app.plugins.config).base == '':
        issues.append(make_issue(
            'warning', 'website-hides-client', 'website.base',
            'the site and the client are both at the root, where the site answers: '
            'client: role: admin puts the client under /admin/', 'website'))
    return issues


register_section('website', check=check)
register_web('website', handle, base=lambda config: (config.get('website') or {}).get('base'))
