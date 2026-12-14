"""
The site of the application, mounted where `website: base` says (kitebase.web).

A page is rendered for the anonymous visitor: a context holding the role
`website.visitor`, which the application grants what a stranger may read. The
data a page shows comes from the query of the dispatcher, under that context.

A page is `<base>/<name>`, built by engine.Site from the site folder; the files
under `<base>/_assets/` come from `<folder>/assets/`, the compiled CSS among them;
`<base>/_widgets/<type>.js` is the script of a widget.
"""
import logging
import mimetypes
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import kitebase.context
from kitebase.access import AccessDenied
from kitebase.errors import NotFound, Refusal
from kitebase.web import WebReply, WebRequest, register_web

from website.engine import PageNotFound, Site, SiteError, load_widgets

log = logging.getLogger('kitebase')

ASSETS = '_assets/'
VISITOR_ROLE = 'website.visitor'
SCRIPTS = '_widgets/'


def options(app: Any) -> Dict[str, Any]:
    """The `website:` section of the application's config.yaml, with its defaults."""
    found = (getattr(app.plugins, 'config', None) or {}).get('website') or {}
    return {'base': found.get('base'),
            'folder': app.plugins.resolve_path(found.get('folder') or 'site')}


def plugin_folders(app: Any, name: str) -> List[Tuple[str, Path]]:
    """(plugin, folder) for each plugin with a `<name>/` folder, in plugin order."""
    pm = app.plugins
    return [(p, pm.plugins[p].plugin_dir / name) for p in pm.sorted
            if (pm.plugins[p].plugin_dir / name).is_dir()]


_SITES: Dict[int, Site] = {}


def site_of(app: Any) -> Site:
    """The site of this application, built once: its widgets are read at startup."""
    site = _SITES.get(id(app))
    if site is None:
        opts = options(app)
        templates = [opts['folder'] / 'templates'] + \
            [folder for _, folder in reversed(plugin_folders(app, 'templates'))]
        icons = [opts['folder'] / 'icons'] + [folder for _, folder in reversed(plugin_folders(app, 'icons'))]
        site = Site(opts['folder'], load_widgets(plugin_folders(app, 'widgets')),
                    [t for t in templates if t.is_dir()], opts['base'] or '',
                    [i for i in icons if i.is_dir()], fetch,
                    dict(plugin_folders(app, 'templates')))
        _SITES[id(app)] = site
    return site


def visitor() -> Dict[str, Any]:
    """The context of whoever looks at the site without logging in."""
    return {'username': 'anonymous', 'roles': [VISITOR_ROLE]}


def fetch(query: Dict[str, Any], offset: int,
          limit: Optional[int]) -> Optional[Tuple[List[Dict[str, Any]], int]]:
    """The rows of a query and their total, read as the current context may; None if refused."""
    from kitebase.endpoint_db import db_query
    if limit:
        query = {**query, 'limit': limit, 'offset': offset}
    try:
        answer = db_query({'format': 'records', 'query': query, 'count': True})
    except AccessDenied as e:
        log.warning("website: the visitor may not read %s (%s): the list shows as empty",
                    query.get('table'), e)
        return None
    except Refusal as e:
        raise SiteError(f"query on {query.get('table')}: {e}") from e
    return answer['data']['records'], answer['data']['total']


def asset(site: Site, path: str) -> WebReply:
    root = (site.root / 'assets').resolve()
    target = (root / path).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise NotFound(f'No file {path}')
    kind = mimetypes.guess_type(target.name)[0] or 'application/octet-stream'
    return WebReply(target.read_bytes(), content_type=kind, headers={'Cache-Control': 'no-cache'})


def handle(app: Any, request: WebRequest) -> WebReply:
    site = site_of(app)
    if request.path.startswith(ASSETS):
        return asset(site, request.path[len(ASSETS):])
    if request.path.startswith(SCRIPTS) and request.path.endswith('.js'):
        script = site.script(request.path[len(SCRIPTS):-len('.js')])
        if script is None:
            raise NotFound(f'No script {request.path}')
        return WebReply(script.read_bytes(), content_type='text/javascript; charset=utf-8',
                        headers={'Cache-Control': 'no-cache'})
    try:
        with kitebase.context.use(visitor()):
            return WebReply(site.render(request.path, request.query))
    except PageNotFound as e:
        raise NotFound(str(e)) from e
    except SiteError as e:
        # The site author's mistake, said where it is: the page to fix and the field.
        from html import escape
        return WebReply(f'<!doctype html><meta charset="utf-8"><title>Site error</title>'
                        f'<h1>The page could not be built</h1><pre>{escape(str(e))}</pre>', 500)


register_web('website', handle, base=lambda config: (config.get('website') or {}).get('base'))
