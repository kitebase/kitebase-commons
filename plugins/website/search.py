"""What a search engine reads beside the pages: where they are, and what they are about.

`robots.txt` and `sitemap.xml` are made from the site itself: every page a visitor may
see, reached by the links as the export reaches them, so a new record is there with
nothing to declare. A page leaves them with `search: false`, or because it asks who is
looking (`access:`). A live site visits itself once a day, at the first request.

`schema_org:` on a page says in the words of https://schema.org what the page is about, an
article and who wrote it, a product, a shop and its hours. It is read by machines alone and
holds only what the page shows: the engines take anything else for a trick.
"""
import json
import logging
import re
import threading
import time
from html import escape, unescape
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, unquote, urlsplit

from website.engine import Site, SiteError

log = logging.getLogger('kitebase')

SITEMAP = 'sitemap.xml'
ROBOTS = 'robots.txt'
# How long the visit of a live site is good for
FRESH = 86400
LINK = re.compile(r'<a\s[^>]*?href="([^"]*)"')


def visit(site: Site) -> List[str]:
    """The pages to find, by name: those of the site and those their links lead to, as
    whoever is looking now may see them. A page with a mistake is left out, and said."""
    todo: List[Tuple[str, Dict[str, str]]] = [(name, {}) for name in site.loader.names()]
    seen = {(name, ()) for name, _ in todo}
    found = []
    while todo:
        name, turn = todo.pop(0)
        try:
            html = site.render(name, turn)
        except SiteError as e:
            log.info("website: not in the sitemap: %s", e)
            continue
        if site.indexed and not turn:
            found.append(name)
        for href in LINK.findall(html):
            parts = urlsplit(unescape(href))
            if parts.netloc or parts.scheme or not parts.path.startswith(f'{site.base}/'):
                continue
            target = unquote(parts.path[len(site.base):]).strip('/')
            # The further pages of a list, which lead to the records that are not in the first
            turns = {k: v for k, v in parse_qsl(parts.query) if v.isdigit()}
            key = (target, tuple(sorted(turns.items())))
            if key not in seen and '.' not in target:
                seen.add(key)
                todo.append((target, turns))
    return found


def sitemap(site: Site, names: List[str]) -> str:
    """The pages `names` with their whole addresses."""
    rows = ''.join(f'  <url><loc>{escape(site.absolute(f"/{name}"))}</loc></url>\n' for name in sorted(names))
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{rows}</urlset>\n')


def robots(site: Site) -> str:
    """The site's own `robots.txt`, or one that opens every page and says where the list is.
    Nothing is closed here: what a visitor may not see is the business of the permissions."""
    own = site.root / ROBOTS
    if own.is_file():
        return own.read_text(encoding='utf-8')
    where = f'\nSitemap: {site.absolute(f"/{SITEMAP}")}\n' if site.address else ''
    return f'User-agent: *\nDisallow:\n{where}'


_visits: Dict[Path, Tuple[float, str]] = {}
_visiting = threading.Lock()


def live_sitemap(root: Path, build: Any) -> str:
    """The sitemap of the site in the folder `root`, visited again when the last one is old.
    `build()` gives a site to visit, apart from the one that is answering."""
    with _visiting:
        kept = _visits.get(root)
        if kept is None or time.monotonic() - kept[0] > FRESH:
            site = build()
            kept = _visits[root] = (time.monotonic(), sitemap(site, visit(site)))
    return kept[1]


# ── schema.org ────────────────────────────────────────────────────────────────

# The fields of schema.org that hold an address, made whole
ADDRESSES = {'url', 'image', 'logo', 'screenshot', 'thumbnailUrl', 'contentUrl', 'downloadUrl', 'installUrl'}


def _said(value: Any, site: Site, key: str = '') -> Any:
    """A part of `schema_org:`, `type` as it is written there, without what is empty."""
    if isinstance(value, dict):
        out = {('@type' if k == 'type' else k): said for k, v in value.items()
               if (said := _said(v, site, k)) is not None}
        return out if set(out) - {'@type'} else None        # a name with nothing about it
    if isinstance(value, list):
        return [said for v in value if (said := _said(v, site, key)) is not None] or None
    if value is None or value == '':
        return None
    if key in ADDRESSES:
        return site.absolute(str(value)) if site.address else None
    return value if isinstance(value, (bool, int, float, str)) else str(value)


def facts(site: Site, declared: List[Any]) -> Optional[str]:
    """The JSON-LD of what a page declares, to stand in a <script>; None for nothing.

    Raises:
        SiteError: if a declaration does not say its `type`
    """
    found = []
    for spec in declared:
        for one in spec if isinstance(spec, list) else [spec]:
            if not isinstance(one, dict) or not one.get('type'):
                raise SiteError("schema_org: a mapping with a type, as "
                                "{type: Article, headline: ...} (https://schema.org)")
            said = _said(one, site)
            if said:
                found.append({'@context': 'https://schema.org', **said})
    if not found:
        return None
    return json.dumps(found[0] if len(found) == 1 else found, ensure_ascii=False).replace('<', '\\u003c')
