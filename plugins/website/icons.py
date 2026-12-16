"""
The icons of a site, by name.

    icon: truck          # Lucide, which comes with the plugin: the one of the admin's menus
    icon: bi:truck       # another set, its file put in an icons/ folder
    icon: our-logo       # our-logo.svg in an icons/ folder, the site's own first

A set is a file as Iconify publishes them, one for each library and all in one
format (https://github.com/iconify/icon-sets, folder json/): `bi.json` is
Bootstrap's and answers to `bi:`. It is used as it comes, so an update is the new
file in its place. A set is read the first time a page names it, and a page
carries only the drawings it shows.
"""
import difflib
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

log = logging.getLogger('kitebase')

DEFAULT_SET = 'lucide'


class Icons:
    """The icons of the `icons/` folders; the first folder that has a name wins."""

    def __init__(self, folders: List[Path]) -> None:
        self.own: Dict[str, Path] = {}
        self.sets: Dict[str, Path] = {}
        for folder in folders:
            for path in sorted(folder.glob('*.svg')):
                self.own.setdefault(path.stem, path)
            for path in sorted(folder.glob('*.json')):
                self.sets.setdefault(path.stem, path)
        self._read: Dict[str, Dict[str, Any]] = {}

    def _set(self, prefix: str) -> Dict[str, Any]:
        if prefix not in self._read:
            path = self.sets.get(prefix)
            try:
                self._read[prefix] = json.loads(path.read_text(encoding='utf-8')) if path else {}
            except ValueError as e:         # a download that went wrong: its icons are not there
                log.warning("website: %s is not a set of icons: %s", path, e)
                self._read[prefix] = {}
        return self._read[prefix]

    def svg(self, name: str) -> Optional[str]:
        """The drawing of an icon as an `<svg>`, None when there is no such icon."""
        if name in self.own:
            return self.own[name].read_text(encoding='utf-8').strip()
        prefix, _, short = name.rpartition(':')
        found = self._set(prefix or DEFAULT_SET)
        icons = found.get('icons') or {}
        short = (found.get('aliases') or {}).get(short, {}).get('parent', short)
        if short not in icons:
            return None
        icon = icons[short]
        # 16 is the side a set means when it says none.
        width, height = (icon.get(k, found.get(k, 16)) for k in ('width', 'height'))
        return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}">{icon["body"]}</svg>'

    def __contains__(self, name: str) -> bool:
        return self.svg(name) is not None

    def names(self) -> List[str]:
        """Every name a page may write, the retired ones aside."""
        out = list(self.own)
        for prefix in sorted(self.sets):
            before = '' if prefix == DEFAULT_SET else f'{prefix}:'
            out += [before + n for n, icon in (self._set(prefix).get('icons') or {}).items()
                    if not icon.get('hidden')]
        return sorted(set(out))

    def like(self, name: str, most: int = 5) -> List[str]:
        """The names that look like this one, for who has written one that is not there."""
        prefix = name.rpartition(':')[0]
        names = [n for n in self.names() if n.rpartition(':')[0] == prefix]
        holding = [n for n in names if name in n]
        return (holding + [n for n in difflib.get_close_matches(name, names, most) if n not in holding])[:most]

    def search(self, text: str, most: int = 120) -> List[str]:
        """The names that hold every word of `text`, the shortest first."""
        words = text.lower().split()
        found = [n for n in self.names() if words and all(w in n for w in words)]
        return sorted(found, key=lambda n: (len(n), n))[:most]
