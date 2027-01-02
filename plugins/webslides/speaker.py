"""The speaker's panel, and who it is for.

The panel shows the notes, and a page of the site has no login of the staff: whoever
reaches it reads them. So it is there only where config.yaml says so, usually the
computer one speaks from, and never in an export:

    webslides:
      panel: true
"""
from typing import Any, Dict, List, Optional

import kitebase.utils
from kitebase import access
from kitebase.endpoints import endpoint

from website.engine import Site, SiteError
from website.routes import site_of


def panel_on(app: Any) -> bool:
    found = (getattr(app.plugins, 'config', None) or {}).get('webslides') or {}
    return found.get('panel') is True


def decks(site: Site) -> List[Dict[str, str]]:
    """The presentations among the pages of the site, [{title, href}]. A page that cannot be
    read is not for the panel to say: whoever opens it is told."""
    found = []
    for name in site.loader.names():
        try:
            page = site.loader.raw(name)
        except SiteError:
            continue
        if (page.get('frame') or site.config(name).get('frame')) == 'slides' and site.allows(page.get('access')):
            found.append({'title': str(page.get('title') or name), 'href': site.url(f'/{name}')})
    return sorted(found, key=lambda d: d['title'].lower())


@endpoint('webslides_speaker', access=access.AUTHENTICATED, quiet=True)
def webslides_speaker(params: Dict[str, Any]) -> bool:
    """Whether the notes may be read here."""
    return panel_on(kitebase.utils.get_app())


@endpoint('webslides_decks', access=access.AUTHENTICATED)
def webslides_decks(params: Dict[str, Any]) -> Optional[List[Dict[str, str]]]:
    """The presentations the panel offers, None where there is no panel."""
    app = kitebase.utils.get_app()
    return decks(site_of(app)) if panel_on(app) else None
