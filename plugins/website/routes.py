"""
The site of the application, mounted where `website: base` says (kitebase.web).

A page is rendered for the anonymous visitor: a context holding the role
`website.visitor`, which the application grants what a stranger may read. The
data a page shows comes through the dispatcher (app.call), under that context.

A page is `<base>/<name>`, built by engine.Site from the site folder; the files
under `<base>/_assets/` come from `<folder>/assets/`, the compiled CSS among them;
`<base>/_widgets/<type>.js` is the script of a widget.
"""
import logging
import mimetypes
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import kitebase.context
import kitebase.utils
from kitebase.errors import NotFound
from kitebase.web import WebReply, WebRequest, register_web

from website.engine import PageNotFound, Site, SiteError, SourceRefused, load_widgets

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


def site_of(app: Any, api: str = '') -> Site:
    """The site of this application, built once: its widgets are read at startup.
    `api` is where the API is mounted, as the request says."""
    site = _SITES.get(id(app))
    if site is None:
        opts = options(app)
        templates = [opts['folder'] / 'templates'] + \
            [folder for _, folder in reversed(plugin_folders(app, 'templates'))]
        icons = [opts['folder'] / 'icons'] + [folder for _, folder in reversed(plugin_folders(app, 'icons'))]
        site = Site(opts['folder'], load_widgets(plugin_folders(app, 'widgets')),
                    [t for t in templates if t.is_dir()], opts['base'] or '',
                    [i for i in icons if i.is_dir()], fetch,
                    dict(plugin_folders(app, 'templates')), api)
        _SITES[id(app)] = site
    return site


def visitor() -> Dict[str, Any]:
    """The context of whoever looks at the site without logging in."""
    return {'username': 'anonymous', 'roles': [VISITOR_ROLE]}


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
    if reply.get('status') != 'success':
        if reply.get('code') in (403, 404):
            log.warning("website: %s answered %s (%s): nothing to show",
                        what, reply.get('code'), reply.get('message'))
            return None
        refused = SourceRefused if reply.get('code') == 400 else SiteError
        raise refused(f"{what}: {reply.get('message')}")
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


def handle(app: Any, request: WebRequest) -> WebReply:
    site = site_of(app, request.api)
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
