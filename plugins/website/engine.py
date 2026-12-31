"""
The site engine: a page is a tree of widgets in YAML, built in three phases.

1. **load**: parse the page, merge the page it `extends` (deep_merge: mappings
   merge, lists and scalars are replaced), prune what is `disabled: true`, then
   expand the `include`s of particles, each with its `with:` merged on top. At
   the end of this phase the tree is complete.
2. **validate**: every widget against the schema of its type. The one place
   where defaults are applied, values coerced and a variant that does not exist
   falls back to the default with a warning. A broken page is an error that
   names the path of the field.
3. **render**: pure and recursive. A template receives the validated values
   and decides nothing: `w` the properties, `v` the values its variants map to,
   `render()` for the children, `md()` for markdown, `url()` for links,
   `icon()` for an icon, `compose()` to build on another widget, `uid()` for
   a name unique in the page, `listing()` for the rows of a query.

A widget is two files in a `widgets/` folder of any plugin: `<type>.yaml`, its
schema, and `<type>.html`, its template. A widget that needs behaviour adds
`<type>.js`, loaded by the pages that use the widget: the template's HTML reads
on its own, the script only enhances it. `_properties.yaml` holds properties
several widgets share (`use: tone`). The site's own `widgets/` come after
the plugins', for what only that site draws. A type already registered by
another plugin is an error, unless the new schema says `replaces: true`. An icon is
a name of Lucide, of another set or a file of the site (icons.py).

The frame of a page is `_page.html`, with the blocks `head`, `header`, `main`
and `footer`. A page (or site.yaml, for every page) says `frame: <name>` to be
drawn in `_page_<name>.html` instead, which extends `_page.html` and rewrites
the blocks it changes; `aside:` holds widgets drawn beside the content. A
plugin's frame is reachable as `<plugin>/_page.html`, so a site that replaces
`_page.html` can still extend the one it replaces.

A page file named `[id].yaml` answers every name in its folder that has no
file of its own: `books/42` is `pages/books/[id].yaml` with `{path.id}` = '42'.
Its `record:` is a source, and the page is the record that source answers
with, `{record.title}` in its texts; no record is no page, a 404.

A source is where data comes from, read as the current context may: `query:`
in the syntax of the querybuilder (with `variants:` for its images), or
`endpoint:` with its `params:`. A list and a page read through the same one.
Any property may come from a source too, `{from: <source>, item: ...}`: a
list is the item filled by each row, so a gallery or a carousel shows what the
data holds (`limit:` keeps the first rows); any other property is the item
filled by the first row, `image: {from: ..., item: "{url}"}`, and with no row
it is as if it were not written.

`access:` on a page, on any widget or on an item of the menu shows it only to
whoever holds it: a permission (`Loan.read`), `$user` for whoever has logged
in, `$anonymous` for whoever has not. A page refused to the anonymous visitor
asks to log in; refused to someone logged in, it is not there.

How the widgets look is the theme's (themes.py), named by `theme:` on the site
or on a page: the tokens behind their classes, and the variant a widget takes
when the page names none, and the frame: where the header stays, how the menu
looks and opens, the footer (`templates/_frame.yaml`), and the rhythm: how the
bands of a page follow one another (`rhythm()`). A page chooses among variants and writes no style:
a look that is missing is a token, a variant or a widget to add. In a template
`style=` only carries a value into a CSS variable (`--cols`, `--image`).

A widget whose schema names an `endpoint:` asks it for its data before it is
drawn, with its properties as the parameters, as the current context may: the
template reads the answer as `d` (None when it is refused), so a statistic
keeps its own shape and its computation stays in Python, behind the
endpoint's permission.

A widget that fills the width of the page says `band:` in its schema, `solid`
when one colour fills it and `filled` otherwise, and puts `w.rhythm` among the
classes of its root: the rhythm of the theme ties it to its neighbours.

Where the site is published (`website: url:`) is what makes an address whole, for
whoever reads it outside a browser: the `feed:` of a page (feed.py), served beside it
as `feed.xml`, and the picture a social network shows with a link, the `image:` of
the page or of the site. What the search engines ask is in search.py.

A widget whose output depends on who is looking says `viewer: true` in its
schema: an export leaves it out.

This module knows no application: `Site` gets the folders it reads and the
function that reads data, which is what lets it be tested on its own.
"""
import base64
import copy
import itertools
import logging
import math
import re
from urllib.parse import quote, urlencode
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import yaml
from jinja2 import (ChoiceLoader, Environment, FileSystemLoader, FunctionLoader, PrefixLoader,
                    StrictUndefined, TemplateNotFound)
from markdown_it import MarkdownIt
from markdown_it.token import Token
from markupsafe import Markup

from kitebase.utils import deep_merge

from website import feed
from website.dates import readable
from website.icons import Icons
from website.words import LANGUAGES, say

log = logging.getLogger('kitebase')

PROPERTY_TYPES = {'text', 'markdown', 'image', 'icon', 'color', 'number', 'boolean',
                  'select', 'list', 'group', 'widgets', 'object'}
# A field of a row in the text of a list's item: {title}, {publisher.name}.
FIELD = re.compile(r'\{([a-z_][a-z0-9_.]*)(\|date)?\}')

# The rows of a source and their total, or None when the viewer may not read them:
# fetch(source, offset, limit).
Fetch = Callable[[Dict[str, Any], int, Optional[int]], Optional[Tuple[List[Dict[str, Any]], int]]]
# What any widget may carry besides its schema: the engine reads them.
ENGINE_KEYS = {'type', 'id', 'access'}
PAGE_KEYS = {'title', 'description', 'theme', 'lang', 'frame', 'access', 'record', 'content',
             'aside', 'image', 'feed', 'search', 'schema_org', 'keyphrase', 'review'}
NAME = re.compile(r'^[a-z0-9][a-z0-9_-]*$')
# A page that answers every name of its folder: pages/books/[id].yaml.
PARAMETER = re.compile(r'^\[([a-z_][a-z0-9_]*)\]$')
BASE_NAME = re.compile(r'^_?[a-z0-9][a-z0-9_-]*$')


class SiteError(Exception):
    """A page, a particle or a widget that cannot be built, said with its path."""


class SourceRefused(SiteError):
    """A source that refused what it was asked (a 400): the value of a page's
    name that does not fit its record, as `books/abc` where the id is a number."""


class LoginRequired(SiteError):
    """A page the anonymous visitor may not see, where logging in might open it."""


class PageNotFound(SiteError):
    pass


# ── Widgets ──────────────────────────────────────────────────────────────────

@dataclass
class Prop:
    name: str
    type: str
    default: Any = None
    required: bool = False
    options: Optional[Dict[str, Any]] = None     # select: name -> what the template uses
    of: List['Prop'] = field(default_factory=list)
    description: str = ''


@dataclass
class Widget:
    type: str
    name: str
    category: str
    description: str
    props: Dict[str, Prop]
    template: Path
    plugin: str
    example: Optional[Dict[str, Any]] = None
    script: Optional[Path] = None
    viewer: bool = False
    band: Optional[str] = None          # solid | filled: it crosses the page
    endpoint: Optional[str] = None      # asked for `d` before the template is drawn


def _prop(raw: Dict[str, Any], shared: Dict[str, Dict[str, Any]], where: str) -> Prop:
    raw = dict(raw)
    if 'use' in raw:
        used = raw.pop('use')
        if used not in shared:
            raise SiteError(f"{where}: 'use: {used}' is not in any _properties.yaml")
        base = copy.deepcopy(shared[used])
        base.setdefault('name', used)
        only = raw.pop('options', None)
        base.update(raw)
        if only is not None:           # a list of names: the subset this widget offers
            base['options'] = {k: base['options'][k] for k in only}
        raw = base
    name, kind = raw.get('name'), raw.get('type')
    if not name or kind not in PROPERTY_TYPES:
        raise SiteError(f"{where}: a property has a name and a type among "
                        f"{', '.join(sorted(PROPERTY_TYPES))}, as in "
                        f"'- {{name: title, type: text}}'")
    options = raw.get('options')
    if kind == 'select':
        if isinstance(options, list):
            options = {o: o for o in options}
        if not isinstance(options, dict) or not options:
            raise SiteError(f"{where}.{name}: a select lists its options")
        if raw.get('default') is not None and raw['default'] not in options:
            raise SiteError(f"{where}.{name}: default {raw['default']!r} is not an option")
    of = [_prop(p, shared, f'{where}.{name}') for p in raw.get('of') or []]
    return Prop(name, kind, raw.get('default'), bool(raw.get('required')),
                options, of, raw.get('description', ''))


def load_widgets(folders: List[Tuple[str, Path]]) -> Dict[str, Widget]:
    """The widgets of the `widgets/` folders, in plugin order: (plugin, folder)."""
    shared: Dict[str, Dict[str, Any]] = {}
    for plugin, folder in folders:
        common = folder / '_properties.yaml'
        if common.exists():
            for name, spec in (_read(common, str(common)) or {}).items():
                if name in shared:
                    raise SiteError(f"{common}: shared property '{name}' is already defined")
                shared[name] = spec

    widgets: Dict[str, Widget] = {}
    for plugin, folder in folders:
        for schema in sorted(folder.glob('*.yaml')):
            if schema.name.startswith('_'):
                continue
            kind = schema.stem
            where = f'{plugin}/widgets/{schema.name}'
            data = _read(schema, where) or {}
            template = schema.with_suffix('.html')
            if not template.exists():
                raise SiteError(f"{where}: the template {template.name} is missing")
            if kind in widgets and not data.get('replaces'):
                raise SiteError(f"{where}: widget '{kind}' is already defined by "
                                f"{widgets[kind].plugin}; write 'replaces: true' to take its place")
            props = [_prop(p, shared, where) for p in data.get('properties') or []]
            asks = data.get('endpoint')
            if asks is not None and not (isinstance(asks, str) and asks):
                raise SiteError(f"{where}: endpoint: is the name of the endpoint its data come from")
            band = data.get('band')
            if band not in (None, 'solid', 'filled'):
                raise SiteError(f"{where}: band: solid or filled, not {band!r}")
            script = schema.with_suffix('.js')
            widgets[kind] = Widget(kind, data.get('name', kind), data.get('category', 'content'),
                                   data.get('description', ''), {p.name: p for p in props},
                                   template, plugin, data.get('example'),
                                   script if script.exists() else None, bool(data.get('viewer')),
                                   band, asks)
    return widgets


def load_frame(folder: Path) -> Dict[str, Prop]:
    """What a theme may choose for the frame of the page: `templates/_frame.yaml`,
    written as the properties of a widget."""
    shared = _read(folder / 'widgets/_properties.yaml', '_properties.yaml')
    where = 'templates/_frame.yaml'
    return {p.name: p for p in (_prop(raw, shared, where) for raw in _read(folder / where, where))}


# ── Phase 1: load ────────────────────────────────────────────────────────────

def _read(path: Path, what: str) -> Any:
    try:
        return yaml.safe_load(path.read_text(encoding='utf-8'))
    except yaml.YAMLError as e:
        # What a text trips on most, and YAML says without naming the way out.
        hint = "\nA text with ? : or , in it wants quotes inside { }." if 'flow' in str(e) else ''
        raise SiteError(f"{what}: {e}{hint}") from e


FRAME = load_frame(Path(__file__).parent)
# In the tab of a site that names no `icon:`; in the page itself, so it is there in an export too.
ICON = 'data:image/svg+xml;base64,' + base64.b64encode(
    (Path(__file__).parent / 'favicon.svg').read_bytes()).decode('ascii')


def _prune(node: Any) -> Any:
    """Drop every widget marked `disabled: true`, before anything expands."""
    if isinstance(node, list):
        return [_prune(n) for n in node if not (isinstance(n, dict) and n.get('disabled') is True)]
    if isinstance(node, dict):
        return {k: _prune(v) for k, v in node.items()
                if not (isinstance(v, dict) and v.get('disabled') is True)}
    return node


def _is_include(node: Any) -> bool:
    return isinstance(node, dict) and (node.get('type') == 'include' or isinstance(node.get('include'), str))


class Loader:
    """Pages and particles of one site folder."""

    def __init__(self, root: Path, more: Optional[List[Path]] = None) -> None:
        self.pages = root / 'pages'
        self.particles = root / 'particles'
        self.more = list(more or [])     # the pages plugins bring (login), after the site's

    def names(self) -> List[str]:
        """The pages of the site with a name of their own: neither a base nor a `[parameter]`."""
        found = []
        for path in sorted(self.pages.rglob('*.yaml')):
            parts = path.relative_to(self.pages).with_suffix('').parts
            if all(NAME.match(p) for p in parts):
                found.append('/'.join(parts[:-1] if parts[-1] == 'index' else parts))
        return found

    def file(self, name: str, base: bool = False) -> Path:
        """pages/<name>.yaml or pages/<name>/index.yaml. A segment starting with
        `_` is a base: extended by pages, never served (`base=False`)."""
        parts = [p for p in name.split('/') if p]
        pattern = BASE_NAME if base else NAME
        if any(not pattern.match(p) for p in parts):
            raise PageNotFound(f"No page '{name}'")
        for pages in [self.pages, *self.more]:
            target = pages.joinpath(*parts) if parts else pages / 'index'
            for candidate in (target.with_suffix('.yaml'), target / 'index.yaml'):
                if candidate.is_file():
                    return candidate
        raise PageNotFound(f"No page '{name or 'index'}'")

    def find(self, name: str) -> Tuple[Path, Dict[str, str]]:
        """The file of a page that is asked for, and the values of its `[parameter]`."""
        try:
            return self.file(name), {}
        except PageNotFound:
            parts = [p for p in name.split('/') if p]
            if not parts or any(not NAME.match(p) for p in parts):
                raise
            folder = self.pages.joinpath(*parts[:-1])
            found = [(f, m.group(1)) for f in sorted(folder.glob('*.yaml'))
                     if (m := PARAMETER.match(f.stem))] if folder.is_dir() else []
            if len(found) > 1:
                raise SiteError(f"pages/{'/'.join(parts[:-1])}: one [parameter] page per folder, "
                                f"not {', '.join(f.name for f, _ in found)}")
            if not found:
                raise
            return found[0][0], {found[0][1]: parts[-1]}

    def raw(self, name: str, seen: Tuple[str, ...] = (),
            path: Optional[Path] = None) -> Dict[str, Any]:
        """A page with what it extends merged under it."""
        if name in seen:
            raise SiteError(f"extends cycle: {' -> '.join(seen + (name,))}")
        try:
            path = path or self.file(name, base=bool(seen))
        except PageNotFound:
            if not seen:
                raise
            raise SiteError(f"pages/{seen[-1]}: extends '{name}', which does not exist")
        data = _read(path, f'pages/{name}') or {}
        if not isinstance(data, dict):
            raise SiteError(f"pages/{name}: a page is a mapping, with its widgets under 'content'")
        parent = data.pop('extends', None)
        if parent is None:
            return data
        merged = copy.deepcopy(self.raw(str(parent), seen + (name,)))
        deep_merge(merged, data)
        return merged

    def particle(self, node: Dict[str, Any], seen: Tuple[str, ...]) -> Any:
        ref = str(node.get('ref') or node.get('include'))
        if ref in seen:
            raise SiteError(f"include cycle: {' -> '.join(seen + (ref,))}")
        if not NAME.match(ref.replace('/', '-')):
            raise SiteError(f"No particle '{ref}'")
        path = self.particles.joinpath(*ref.split('/')).with_suffix('.yaml')
        if not path.is_file():
            raise SiteError(f"No particle '{ref}' (particles/{ref}.yaml)")
        fragment = _read(path, f'particles/{ref}')
        if node.get('with') is not None and isinstance(fragment, dict):
            fragment = copy.deepcopy(fragment)
            deep_merge(fragment, copy.deepcopy(node['with']))
        return self.expand(_prune(fragment), seen + (ref,))

    def expand(self, node: Any, seen: Tuple[str, ...] = ()) -> Any:
        if isinstance(node, list):
            out: List[Any] = []
            for n in node:
                if _is_include(n):
                    fragment = self.particle(n, seen)
                    out.extend(fragment if isinstance(fragment, list) else [fragment])
                else:
                    out.append(self.expand(n, seen))
            return out
        if _is_include(node):
            return self.particle(node, seen)
        if isinstance(node, dict):
            return {k: self.expand(v, seen) for k, v in node.items()}
        return node

    def load(self, name: str) -> Tuple[Dict[str, Any], Dict[str, str]]:
        """The page, complete, and the values of the parameter of its name."""
        path, params = self.find(name)
        page = self.raw(name, path=path)
        page.pop('defs', None)          # YAML anchors live there, already resolved
        return self.expand(_prune(page)), params


# ── Phase 2: validate ────────────────────────────────────────────────────────

class Validator:
    def __init__(self, widgets: Dict[str, Widget], icons: Optional[Icons] = None,
                 image: Optional[Callable[[str], str]] = None,
                 rows: Optional[Callable[[Dict[str, Any], str], List[Any]]] = None,
                 allows: Optional[Callable[[Optional[str]], bool]] = None,
                 defaults: Optional[Dict[str, Dict[str, Any]]] = None,
                 say: Callable[[str], str] = str) -> None:
        self.widgets = widgets
        self.say = say              # the words of a schema, in the language of the page
        self.defaults = defaults or {}      # the variants the theme chooses, by widget
        self.icons = icons or Icons([])
        self.image = image          # where an image's URL hangs from (Site.image)
        self.rows = rows            # the items of a list read from a source (Site.rows)
        self.allows = allows        # whether the viewer sees a widget: a refused one reads nothing
        self.reading = True
        self.errors: List[str] = []
        self.warnings: List[str] = []

    def page(self, data: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(data)
        for key in data:
            if key not in PAGE_KEYS:
                self.warnings.append(f"{key}: not a page key ({', '.join(sorted(PAGE_KEYS))})")
        out['content'] = self.children(data.get('content'), 'content')
        if 'aside' in data:
            out['aside'] = self.children(data['aside'], 'aside')
        if 'access' in data and not isinstance(data['access'], str):
            self.errors.append("access: a permission, $user or $anonymous")
        if data.get('frame') is not None and not (
                isinstance(data['frame'], str) and NAME.match(data['frame'])):
            self.errors.append("frame: a name like 'landing', drawn by _page_landing.html")
        if data.get('image') is not None and not isinstance(data['image'], str):
            self.errors.append("image: the address of a picture")
        if 'feed' in data:
            said = data['feed']
            if not isinstance(said, dict) or not isinstance(said.get('item'), dict) or 'from' not in said:
                self.errors.append("feed: {from: <source>, item: {title, href, text, date}}")
            elif unknown := set(said['item']) - set(feed.KEYS):
                self.warnings.append(f"feed.item: {', '.join(sorted(unknown))}: "
                                     f"an item has {', '.join(feed.KEYS)}")
        return out

    def children(self, value: Any, path: str) -> List[Dict[str, Any]]:
        if value is None:
            return []
        if isinstance(value, dict):
            value = [value]
        if not isinstance(value, list):
            self.errors.append(f"{path}: a list of widgets")
            return []
        return [w for i, item in enumerate(value)
                if (w := self.widget(item, f'{path}.{i}')) is not None]

    def widget(self, item: Any, path: str) -> Optional[Dict[str, Any]]:
        if not isinstance(item, dict) or 'type' not in item:
            self.errors.append(f"{path}: a widget is a mapping with a 'type'")
            return None
        spec = self.widgets.get(item['type'])
        if spec is None:
            self.errors.append(f"{path}: unknown widget '{item['type']}' "
                               f"(known: {', '.join(sorted(self.widgets))})")
            return None
        out = {k: item[k] for k in ENGINE_KEYS if k in item}
        if 'access' in item and not isinstance(item['access'], str):
            self.errors.append(f"{path}.access: a permission, $user or $anonymous")
        for key in item:
            if key not in spec.props and key not in ENGINE_KEYS:
                self.warnings.append(f"{path}.{key}: '{spec.type}' has no property '{key}'")
        reading = self.reading
        if self.allows and not self.allows(item.get('access')):
            self.reading = False
        try:
            out.update(self.values(spec.props, {**self.defaults.get(spec.type, {}), **item}, path))
        finally:
            self.reading = reading
        return out

    def values(self, props: Dict[str, Prop], item: Dict[str, Any], path: str) -> Dict[str, Any]:
        return {name: self.value(prop, item.get(name), f'{path}.{name}')
                for name, prop in props.items()}

    def value(self, prop: Prop, value: Any, path: str) -> Any:
        if prop.type == 'widgets':
            return self.children(value, path)
        if prop.type != 'list' and isinstance(value, dict) and 'from' in value:
            value = self.read(value, path, one=True)
        if value is None:
            if prop.required:
                self.errors.append(f"{path}: required")
            if prop.type == 'select':
                return prop.default if prop.default is not None else next(iter(prop.options))
            if prop.type == 'text' and prop.default:
                return self.say(prop.default)
            return copy.deepcopy(prop.default)
        if prop.type == 'select':
            if value in prop.options:
                return value
            fallback = prop.default if prop.default is not None else next(iter(prop.options))
            self.warnings.append(f"{path}: {value!r} is not one of {', '.join(prop.options)}; "
                                 f"{fallback!r} instead")
            return fallback
        if prop.type == 'number':
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                try:
                    return float(value) if '.' in str(value) else int(value)
                except (TypeError, ValueError):
                    self.errors.append(f"{path}: a number, not {value!r}")
                    return prop.default
            return value
        if prop.type == 'boolean':
            if not isinstance(value, bool):
                self.errors.append(f"{path}: true or false, not {value!r}")
                return prop.default
            return value
        if prop.type == 'object':
            if not isinstance(value, dict):
                self.errors.append(f"{path}: a mapping")
                return None
            return copy.deepcopy(value)
        if prop.type == 'group':
            if not isinstance(value, dict):
                self.errors.append(f"{path}: a mapping")
                return None
            return self.values({p.name: p for p in prop.of}, value, path)
        if prop.type == 'list':
            if isinstance(value, dict) and 'from' in value:
                value = self.read(value, path)
            if not isinstance(value, list):
                self.errors.append(f"{path}: a list, or {{from: <source>, item: {{...}}}}")
                return []
            of = {p.name: p for p in prop.of}
            return [self.values(of, v if isinstance(v, dict) else {}, f'{path}.{i}')
                    for i, v in enumerate(value)]
        if isinstance(value, (dict, list)):
            self.errors.append(f"{path}: a text, not a {type(value).__name__}")
            return None
        if prop.type == 'image' and self.image and isinstance(value, str):
            return self.image(value)
        if prop.type == 'icon' and str(value) not in self.icons:
            self.errors.append(f"{path}: no icon '{value}' "
                               + (f"(is it {', '.join(like)}?)" if (like := self.icons.like(str(value)))
                                  else '(https://lucide.dev/icons lists them)'))
            return None
        return str(value)

    def read(self, spec: Dict[str, Any], path: str, one: bool = False) -> Any:
        """The items of a list that comes from a source, or with `one` the item of its
        first row (None without one); nothing for a widget the viewer does not see,
        which is not drawn."""
        empty: Any = None if one else []
        for key in spec:
            if key not in ('from', 'item', 'limit'):
                self.warnings.append(f"{path}.{key}: a value from a source has from, item, limit")
        if one and spec.get('item') is None:
            self.errors.append(f"{path}.item: what the first row fills, as \"{{url}}\"")
            return None
        if not one and not isinstance(spec.get('item'), dict):
            self.errors.append(f"{path}.item: the mapping each row fills, as {{src: \"{{url}}\"}}")
            return []
        if not self.reading:
            return empty
        if self.rows is None:
            self.errors.append(f"{path}.from: this site reads no data")
            return empty
        try:
            items = self.rows(dict(spec, limit=1) if one else spec, path)
        except SiteError as e:
            self.errors.append(str(e))
            return empty
        if one:
            return items[0] if items else None
        return items


# ── Phase 3: render ──────────────────────────────────────────────────────────

JOINS = ('merge', 'space', 'line')
EDGES = ('straight', 'slant', 'wave')


def rhythm(raw: Any, items: List[Dict[str, Any]], chosen: Dict[str, Any],
           widgets: Dict[str, Widget], allows: Callable[[Optional[str]], bool]) -> None:
    """Tie the bands of a page as its theme says: the `rhythm` classes of each, and
    the tone of those that name none. `raw` is the content as the page wrote it.

        alternate: [surface, muted]   # the tones that follow one another
        join: merge                   # two bands of one tone: merge | space | line
        edge: straight                # where the tone changes: straight | slant | wave

    Only what the viewer sees counts: a band that is not drawn ties nothing."""
    tones = chosen.get('alternate') or []
    join, edge = chosen.get('join', 'merge'), chosen.get('edge', 'straight')
    written = raw if isinstance(raw, list) else [raw]
    before: Optional[Dict[str, Any]] = None
    fill: Optional[str] = None      # the colour of `before`, None when it is not one
    turn = 0
    for item, w in zip(written, items):
        band = widgets[w['type']].band
        if not allows(w.get('access')):
            continue
        if not band:
            before = fill = None
            continue
        solid = band == 'solid' and not w.get('image')
        if solid and tones and 'tone' not in item:
            if tones[turn % len(tones)] == fill:
                turn += 1
            w['tone'] = tones[turn % len(tones)]
            turn += 1
        # The page is a surface: a band without a tone shows it.
        color = ('surface' if w.get('tone') == 'none' else w.get('tone')) if solid else None
        w['rhythm'] = ''
        if before is not None:
            if color and color == fill:
                w['rhythm'] = {'merge': 'site-joined', 'line': 'site-ruled'}.get(join, '')
            elif edge != 'straight' and (color or fill):
                # The band of one colour draws the edge, over the other one.
                over, under = (w, before) if color else (before, w)
                side, room = ('up', 'bottom') if color else ('down', 'top')
                over['rhythm'] += f' site-edge-{side} site-edge-{edge}'
                under['rhythm'] += f' site-room-{room}'
        before, fill = w, color


def _field(row: Dict[str, Any], name: str, where: str) -> Any:
    """A field of a row: `title`, or `publisher.name` as a key or as a nested record."""
    if name in row:
        return row[name]
    value: Any = row
    for part in name.split('.'):
        if not isinstance(value, dict) or part not in value:
            raise SiteError(f"{where}: no field '{name}' in the row "
                            f"(fields: {', '.join(sorted(row))})")
        value = value[part]
    return value


def _fill(node: Any, row: Dict[str, Any], where: str, only: bool = False, lang: str = 'en') -> Any:
    """The item of a list with the fields of a row in place of its `{field}`s.

    A text that is a field alone takes the value as it is, a number stays a
    number; inside a longer text the value is written out, None as nothing.
    `{field|date}` is a date as it is read in `lang`.
    With `only`, a field whose first name the row does not hold stays as it is:
    a page fills `{path.id}` and `{record.title}` and leaves its lists' `{title}`.
    """
    if isinstance(node, dict):
        return {k: _fill(v, row, where, only, lang) for k, v in node.items()}
    if isinstance(node, list):
        return [_fill(v, row, where, only, lang) for v in node]
    if not isinstance(node, str):
        return node

    def value(found: 're.Match[str]') -> Any:
        if only and found.group(1).split('.')[0] not in row:
            return found.group(0)
        got = _field(row, found.group(1), where)
        return readable(got, lang) if found.group(2) else got

    alone = FIELD.fullmatch(node)
    if alone:
        return value(alone)
    return FIELD.sub(lambda m: '' if (v := value(m)) is None else str(v), node)


def _source(spec: Any, where: str) -> Dict[str, Any]:
    """A source as fetch takes it: {query, variants} or {endpoint, params}."""
    if not isinstance(spec, dict) or bool(spec.get('query')) == bool(spec.get('endpoint')):
        raise SiteError(f"{where}: a source says either query: (the querybuilder) "
                        f"or endpoint: (with its params:)")
    if spec.get('query'):
        if not isinstance(spec['query'], dict):
            raise SiteError(f"{where}.query: a mapping, as {{table: Book, select: [id, title]}}")
        return {'query': copy.deepcopy(spec['query']),
                'variants': dict(spec.get('variants') or {})}
    if not isinstance(spec['endpoint'], str) or not isinstance(spec.get('params') or {}, dict):
        raise SiteError(f"{where}: endpoint: is a name, params: a mapping")
    return {'endpoint': spec['endpoint'], 'params': copy.deepcopy(spec.get('params') or {})}


def figures(state: Any) -> None:
    """An image alone in its paragraph is a figure, its title the caption."""
    for opened, inline, closed in zip(state.tokens, state.tokens[1:], state.tokens[2:]):
        if opened.type != 'paragraph_open' or inline.type != 'inline':
            continue
        children = inline.children or []
        if len(children) != 1 or children[0].type != 'image':
            continue
        opened.tag = closed.tag = 'figure'
        title = children[0].attrs.pop('title', None)
        if title:
            caption = Token('text', '', 0, content=title)
            children += [Token('caption_open', 'figcaption', 1), caption, Token('caption_close', 'figcaption', -1)]


class Site:
    """One site: its folder, the widgets, the templates of the frame.

    `allowed(access)` answers for the current viewer, `viewer()` is who has logged
    in (None for the anonymous visitor), `login` whether the site has a login.
    `pages` are the folders of the pages plugins bring, after the site's own.

    `static` is a site drawn into files (export.py), where nobody is looking: what
    depends on the viewer is not drawn, and two lists turn their pages each alone.

    `forms_at` is the site that answers the forms, this one unless it is said; a
    static site has to be told, with the whole address.

    `base` is where the site is mounted ('/site', '' at the root): the links of
    the pages are written relative to the site and joined to it here. `api` is
    where the API is mounted ('/kitebase'), which the media files hang from.

    `address` is where the public reads it, whole ('https://example.com/site');
    without it nothing that wants a whole address is drawn.
    """

    def __init__(self, root: Path, widgets: Dict[str, Widget], templates: List[Path],
                 base: str = '', icons: Optional[List[Path]] = None,
                 fetch: Optional[Fetch] = None, named: Optional[Dict[str, Path]] = None,
                 api: str = '', pages: Optional[List[Path]] = None,
                 allowed: Optional[Callable[[str], bool]] = None,
                 viewer: Optional[Callable[[], Optional[Dict[str, Any]]]] = None,
                 login: bool = False,
                 ask: Optional[Callable[[str, Dict[str, Any]], Any]] = None,
                 themes: Optional[Dict[str, Dict[str, Dict[str, Any]]]] = None,
                 static: bool = False, forms_at: Optional[str] = None,
                 address: str = '') -> None:
        self.root = root
        self.themes = themes        # by name, what each chooses: defaults, frame, rhythm
        self.static = static
        self.address = address.rstrip('/')
        self.forms_at = base if forms_at is None else forms_at
        self._theme = ''
        self.widgets = widgets
        self.base = base
        self.api = api
        self.allowed = allowed
        self.viewer = viewer or (lambda: None)
        self.login = login
        self.fetch = fetch
        self.ask = ask              # ask(endpoint, params): its data, None if refused
        self._name = ''
        self.indexed = True         # whether the page drawn last is for the search engines
        self.review: Tuple[Any, ...] = ()       # its `review:`, after the site's (review.py)
        self.keyphrase: Any = None
        self._turns: Dict[str, int] = {}
        self._lang = 'en'
        self._words: Dict[str, Any] = {}
        self._params: Dict[str, str] = {}
        self.icons = Icons(icons or [])
        self._uid = itertools.count(1)
        self._used: set = set()
        self.loader = Loader(root, pages)
        # No raw HTML in markdown: the text may come from people who write in the
        # admin, and a script in it would run on every visitor.
        self.markdown = MarkdownIt('commonmark', {'html': False}).enable('table')
        url = self.url

        def link_open(renderer: Any, tokens: List[Any], idx: int, options: Any, env: Any) -> str:
            """A link in markdown is a link of the site, like the ones in the widgets."""
            tokens[idx].attrSet('href', url(tokens[idx].attrGet('href')))
            return renderer.renderToken(tokens, idx, options, env)

        def image(renderer: Any, tokens: List[Any], idx: int, options: Any, env: Any) -> str:
            tokens[idx].attrSet('src', url(tokens[idx].attrGet('src')))
            tokens[idx].attrSet('loading', 'lazy')
            return renderer.image(tokens, idx, options, env)

        self.markdown.add_render_rule('link_open', link_open)
        self.markdown.add_render_rule('image', image)
        self.markdown.core.ruler.push('figures', figures)
        self.env = Environment(
            loader=ChoiceLoader([
                FunctionLoader(self._widget_template),
                FileSystemLoader([str(t) for t in templates]),
                PrefixLoader({name: FileSystemLoader(str(folder))
                              for name, folder in (named or {}).items()}),
            ]),
            autoescape=True,
            undefined=StrictUndefined,
            trim_blocks=True, lstrip_blocks=True,
        )
        self.env.globals.update(_=self.say, url=self.url, md=self.md, icon=self.icon,
                                compose=self.compose, uid=self.uid, catalog=self.catalog,
                                listing=self.listing, allows=self.allows, viewer=self.viewer,
                                login=login, param=lambda name: self._params.get(name),
                                here=self.here_is, form=self.form, icon_search=self.icons.search)
        # The links to this page, the ones to a section of it included.
        self.env.tests['here'] = lambda href: self.here_is(str(href).split('#')[0])

    def _widget_template(self, name: str) -> Optional[Tuple[str, str, Callable[[], bool]]]:
        if not name.startswith('widget:'):
            return None
        path = self.widgets[name[len('widget:'):]].template
        mtime = path.stat().st_mtime
        return (path.read_text(encoding='utf-8'), str(path),
                lambda: path.exists() and path.stat().st_mtime == mtime)

    def say(self, text: str) -> str:
        """One of the words the site says by itself (words.py), in the language of the page."""
        return say(text, self._lang, self._words)

    def config(self, name: str = '') -> Dict[str, Any]:
        """site.yaml as the page `name` reads it: under `it/`, with what `langs: it:` says over it."""
        path = self.root / 'site.yaml'
        data = (_read(path, 'site.yaml') if path.exists() else {}) or {}
        langs = data.get('langs') or {}
        if not isinstance(langs, dict) or any(
                not NAME.match(str(code)) or not isinstance(own or {}, dict) for code, own in langs.items()):
            raise SiteError("site.yaml: langs: what changes in each further language, as "
                            "{it: {nav: [...], footer: ...}}")
        code = name.split('/')[0]
        return {**data, **(langs[code] or {}), 'lang': code} if code in langs else data

    def versions(self) -> List[Dict[str, Any]]:
        """The languages of the site, the main one first, and where each one leads from the
        page being drawn: the page of the same name (`same`), or the nearest above it."""
        site = self.config()
        langs = site.get('langs') or {}
        if not langs:
            return []
        parts = [p for p in re.sub(r'(^|/)index$', '', self._name).split('/') if p]
        mine = parts.pop(0) if parts and parts[0] in langs else ''
        found = []
        for code in ('', *langs):
            for n in range(len(parts), -1, -1):
                name = '/'.join([code] * bool(code) + parts[:n])
                try:
                    self.loader.file(name)
                except PageNotFound:
                    continue
                lang = code or str(site.get('lang') or 'en')
                found.append({'lang': lang, 'label': LANGUAGES.get(lang, lang), 'href': f'/{name}',
                              'here': code == mine, 'same': n == len(parts)})
                break
        return found

    def url(self, href: Optional[str]) -> str:
        """A link of the site: '/about' and 'about' hang from the base, `media/...` (a
        file's signed URL, as the data carries it) from the API, the rest stays."""
        if not href:
            return f'{self.base}/'
        if href.startswith('media/'):
            return f'{self.api}/{href}'
        if re.match(r'^[a-z][a-z0-9+.-]*:|^#|^//', href):
            return href
        return f"{self.base}/{href.lstrip('/')}"

    def absolute(self, href: Optional[str]) -> str:
        """A link of the site as it is written outside of it, with its host. In a static
        site a page is a folder, and its address ends as the host writes it."""
        url = self.url(href)
        path, mark, rest = url.partition('#')
        if self.static and path.startswith(f'{self.base}/') and not path.endswith('/') \
                and not re.search(r'[.?]', path.rsplit('/', 1)[1]):
            url = f'{path}/{mark}{rest}'
        return self.whole(url)

    def address_here(self) -> str:
        """The one address of the page being drawn: with the page of its lists, and
        without what else came in the request."""
        at = self.absolute('/' + re.sub(r'(^|/)index$', '', self._name))
        if not self._turns:
            return at
        if self.static:
            return at + ''.join(f'{key}/{n}/' for key, n in sorted(self._turns.items()))
        return f'{at}?{urlencode(sorted(self._turns.items()))}'

    def whole(self, url: str) -> str:
        """An address of this host with the host in it; one that has its own stays."""
        if url.startswith(f'{self.base}/') and not url.startswith('//'):
            return self.address + url[len(self.base):]
        if url.startswith('/') and not url.startswith('//'):      # the files of the application
            return '/'.join(self.address.split('/')[:3]) + url
        return url

    def image(self, href: str) -> str:
        """The URL of an image, as any other link."""
        return self.url(href)

    def md(self, text: Optional[str]) -> Markup:
        return Markup(self.markdown.render(text or ''))

    def form(self, name: str) -> Tuple[Any, Optional[str]]:
        """The form `forms/<name>.yaml` (forms.py) and where it is sent, None for nowhere."""
        from website.forms import load_form

        try:
            found = load_form(self.root, name, self.say)
        except PageNotFound as e:
            raise SiteError(str(e)) from e
        at = None if self.static and not self.forms_at else f'{self.forms_at}/_form/{name}'
        if at and self._lang != str(self.config().get('lang') or 'en'):
            at += f'?lang={quote(self._lang)}'      # what is wrong is said in the language of the page
        return found, at

    def here_is(self, href: Optional[str]) -> bool:
        """Whether a link leads to the page being drawn."""
        return self.url(href) == self.url(self._name)

    def icon(self, name: Optional[str], cls: str = '') -> Markup:
        """The SVG of an icon, inline so it takes the colour of the text around it."""
        svg = self.icons.svg(name) if name else None
        if svg is None:
            return Markup('')
        attrs = f'<svg aria-hidden="true" class="{Markup.escape(cls)}" ' if cls else '<svg aria-hidden="true" '
        return Markup(svg.replace('<svg ', attrs, 1))

    def uid(self, prefix: str = 'w') -> str:
        """A name no other widget of the page has, for ids and grouped controls."""
        return f'{prefix}-{next(self._uid)}'

    def validated(self, item: Dict[str, Any], where: str) -> Dict[str, Any]:
        validator = self.validator()
        widget = validator.widget(item, where)
        if validator.errors:
            raise SiteError(f"{where}:\n  " + '\n  '.join(validator.errors))
        return widget

    def validator(self) -> 'Validator':
        return Validator(self.widgets, self.icons, self.image, self.rows, self.allows,
                         self.chosen('defaults'), self.say)

    def chosen(self, what: str) -> Dict[str, Any]:
        """What the theme of the page chooses for its `defaults`, `frame` or `rhythm`."""
        return (self.themes or {}).get(self._theme, {}).get(what) or {}

    def rows(self, spec: Dict[str, Any], where: str) -> List[Dict[str, Any]]:
        """The items of a list property read from its source: `item` filled by each row."""
        if self.fetch is None:
            raise SiteError(f"{where}.from: this site reads no data")
        limit = spec.get('limit')
        if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or limit < 1):
            raise SiteError(f"{where}.limit: a number of rows, not {limit!r}")
        got = self.fetch(_source(spec['from'], f'{where}.from'), 0, limit)
        return [_fill(spec['item'], row, f'{where}.item (row {i + 1})', lang=self._lang)
                for i, row in enumerate(got[0] if got else [])]

    def compose(self, kind: str, **values: Any) -> Markup:
        """Another widget with these values: a widget built on one that exists."""
        return self.render_widgets([self.validated({'type': kind, **values}, f'compose({kind})')])

    def here(self, key: str, page: int, anchor: Optional[str] = None) -> str:
        """This page with `key` at `page` in its query, the other parameters kept."""
        params = {} if self.static else {k: v for k, v in self._params.items() if k != key}
        if page > 1:
            params[key] = str(page)
        query = urlencode(sorted(params.items()))
        return self.url(self._name) + (f'?{query}' if query else '') + (f'#{anchor}' if anchor else '')

    def listing(self, w: Dict[str, Any]) -> Dict[str, Any]:
        """The rows of a list widget's query, each rendered as its item, and the pages.

        The page is in the request: `?page=2`, or `?<id>=2` for a list with an
        id, so two lists in a page turn their pages apart; the links of a list
        with an id lead back to it, not to the top of the page.
        """
        if self.fetch is None:
            raise SiteError("list: this site reads no data")
        size = int(w.get('page_size') or 0)
        key = w.get('id') or 'page'
        asked = self._params.get(key, '1')
        page = int(asked) if asked.isdigit() and int(asked) > 0 else 1
        source = _source(w, 'list')
        got = self.fetch(copy.deepcopy(source), (page - 1) * size, size or None)
        rows, total = got if got is not None else ([], 0)
        last = max(1, math.ceil(total / size)) if size else 1
        if page > last:                     # past the end, from an old link: the last page
            page = last
            got = self.fetch(copy.deepcopy(source), (page - 1) * size, size)
            rows, total = got if got is not None else ([], 0)
        if page > 1:
            self._turns[key] = page
        items = []
        for i, row in enumerate(rows):
            where = f"list.item (row {i + 1})"
            items.append(self.render_widgets([self.validated(_fill(w['item'], row, where, lang=self._lang), where)]))
        return {'items': items, 'total': total, 'page': page, 'pages': last,
                'previous': self.here(key, page - 1, w.get('id')) if page > 1 else None,
                'next': self.here(key, page + 1, w.get('id')) if page < last else None}

    def catalog(self) -> List[Dict[str, Any]]:
        """Every widget with its schema and its example rendered, by category and type."""
        entries = []
        for spec in sorted(self.widgets.values(), key=lambda w: (w.category, w.type)):
            entry = {'widget': spec, 'preview': None, 'error': None}
            if spec.example:
                try:
                    entry['preview'] = self.render_widgets(
                        [self.validated(spec.example, f'{spec.type}.example')])
                except SiteError as e:
                    entry['error'] = str(e)
            entries.append(entry)
        return entries

    def page(self, name: str) -> Tuple[Dict[str, Any], List[str]]:
        """Phases 1 and 2: the validated page, and the warnings it left."""
        raw, params = self.loader.load(name)
        site = self.config(name)
        self._lang = str(raw.get('lang') or site.get('lang') or 'en')
        self._words = site.get('words') or {}
        self._theme = str(raw.get('theme') or site.get('theme') or 'default')
        if not self.allows(raw.get('access')):
            if self.login and self.viewer() is None:
                raise LoginRequired(f"page '{name or 'index'}': log in to see it")
            raise PageNotFound(f"No page '{name or 'index'}'")
        if params:
            raw = _fill(raw, {'path': params}, f"page '{name}'", only=True)
        if 'record' in raw:
            raw = _fill(raw, {'record': self.record(name, raw['record'])}, f"page '{name}'",
                        only=True, lang=self._lang)
        validator = self.validator()
        if self.themes is not None and self._theme not in self.themes:
            validator.warnings.append(f"theme: no theme '{self._theme}' "
                                      f"(known: {', '.join(sorted(self.themes))})")
            self._theme = 'default'
        page = validator.page(raw)
        if 'feed' in page and not self.address:
            validator.warnings.append("feed: needs the address the site is published at: "
                                      "website: url: in config.yaml")
        if validator.errors:
            raise SiteError(f"page '{name or 'index'}':\n  " + '\n  '.join(validator.errors))
        rhythm(raw.get('content'), page['content'], self.chosen('rhythm'), self.widgets, self.allows)
        return page, validator.warnings

    def allows(self, access: Optional[str]) -> bool:
        """Whether the current viewer may see what says `access:`; nothing said is everyone."""
        if not access:
            return True
        if self.static and access in ('$user', '$anonymous'):
            return False
        if self.allowed is None:
            return access == '$anonymous'
        return self.allowed(access)

    def record(self, name: str, spec: Any) -> Dict[str, Any]:
        """The record a page shows: the first row of its source, or no page."""
        if self.fetch is None:
            raise SiteError(f"page '{name}': record: but this site reads no data")
        try:
            got = self.fetch(_source(spec, 'record'), 0, 1)
        except SourceRefused as e:
            log.warning("website: page '%s': %s", name, e)
            raise PageNotFound(f"No page '{name}'") from e
        if not got or not got[0]:
            raise PageNotFound(f"No page '{name}'")
        return got[0][0]

    def variants(self, widget: Widget, values: Dict[str, Any]) -> Dict[str, Any]:
        return {name: prop.options[values[name]] for name, prop in widget.props.items()
                if prop.type == 'select' and values.get(name) in prop.options}

    def render_widgets(self, items: List[Dict[str, Any]]) -> Markup:
        parts = []
        for w in items or []:
            if not self.allows(w.get('access')):
                continue
            spec = self.widgets[w['type']]
            if self.static and spec.viewer:
                log.warning("website: page '%s': '%s' depends on who is looking, left out",
                            self._name or 'index', spec.type)
                continue
            self._used.add(spec.type)
            template = self.env.get_template(f"widget:{w['type']}")
            parts.append(template.render(w=w, v=self.variants(spec, w), d=self.data(spec, w),
                                         render=self.render_widgets))
        return Markup('\n'.join(parts))

    def data(self, spec: Widget, w: Dict[str, Any]) -> Any:
        """What a widget's endpoint answers to its properties; None for a widget without one."""
        if spec.endpoint is None:
            return None
        if self.ask is None:
            raise SiteError(f"{spec.type}: endpoint {spec.endpoint}, but this site reads no data")
        params = {name: w.get(name) for name, prop in spec.props.items() if prop.type != 'widgets'}
        return self.ask(spec.endpoint, params)

    def script(self, kind: str) -> Optional[Path]:
        """The script of a widget type, served at `_widgets/<type>.js`; `_frame` is the
        one of the header."""
        if kind == '_frame':
            return Path(__file__).parent / 'templates/_frame.js'
        spec = self.widgets.get(kind)
        return spec.script if spec else None

    def feed(self, name: str) -> str:
        """The feed of the page `name`, which is not there when the page has none."""
        self._name, self._params = name, {}
        page, _ = self.page(name)
        if 'feed' not in page:
            raise PageNotFound(f"No feed of '{name or 'index'}'")
        if not self.address:
            raise SiteError(f"page '{name or 'index'}': feed: needs the address the site is "
                            f"published at: website: url: in config.yaml")
        site = self.config(name)
        items = self.rows({'limit': feed.LIMIT, **page['feed']}, 'feed')
        return feed.write(self.title(page, site),
                          str(page.get('description') or ''), self._lang, f'/{name}', items, self.absolute)

    def render(self, name: str, params: Optional[Dict[str, str]] = None) -> str:
        """The page `name`; `params` are the parameters of the request (the page of a list)."""
        self._uid = itertools.count(1)
        self._used = set()
        self._name = name
        self._params = dict(params or {})
        self._turns = {}
        page, warnings = self.page(name)
        for warning in warnings:
            log.warning("website: page '%s': %s", name or 'index', warning)
        site = self.site_config()
        body = self.render_widgets(page['content'])
        aside = self.render_widgets(page['aside'] if 'aside' in page else site.get('aside'))
        scripts = [self.url(f'_widgets/{kind}.js') for kind in sorted(self._used)
                   if self.widgets[kind].script]
        frame = page.get('frame') or site.get('frame')
        template = f'_page_{frame}.html' if frame else '_page.html'
        try:
            loaded = self.env.get_template(template)
        except TemplateNotFound:
            raise SiteError(f"page '{name or 'index'}': frame '{frame}' has no template {template}")
        chosen = self.chosen('frame')
        choices = {n: chosen.get(n, prop.default) for n, prop in FRAME.items()}
        # What depends on who is looking is not for who looks for everybody
        self.indexed = page.get('search') is not False and page.get('access') in (None, '$anonymous')
        self.review, self.keyphrase = (site.get('review'), page.get('review')), page.get('keyphrase')
        from website.search import facts
        about = [page['schema_org']] if page.get('schema_org') else []
        if self.at_home():                                     # the site speaks of itself at home
            about += self.site_facts(site)
        versions = self.versions()
        first = self._name.split('/')[0]
        # Said to the search engines only between pages that are the same one
        same = [v for v in versions if v['same']] if self.address and self.indexed and not self._turns else []
        return loaded.render(
            versions=versions, home=first if first in (self.config().get('langs') or {}) else '',
            alternates=[(v['lang'], self.absolute(v['href'])) for v in same] if len(same) > 1 else [],
            indexed=self.indexed, canonical=self.address_here() if self.address else None,
            facts=facts(self, about), title=self.title(page, site),
            site=site, page=page, theme=self._theme, frame=choices,
            look={n: FRAME[n].options[c] for n, c in choices.items()},
            lang=self._lang, body=body, aside=aside, scripts=scripts, social=self.social(page, site),
            icon_url=self.url(site['icon']) if site.get('icon') else ICON,
            feed=self.url(f'/{name}/{feed.FILE}' if name else feed.FILE)
            if 'feed' in page and self.address else None)

    def at_home(self) -> bool:
        """Whether the page being drawn is the first one, of the site or of one of its languages."""
        return not self._name or self._name in (self.config().get('langs') or {})

    def site_facts(self, site: Dict[str, Any]) -> List[Any]:
        """What the home says of the site: its `schema_org:`, and the WebSite it is, by the
        name the engines show above its results, unless the site declares its own."""
        declared = site.get('schema_org') or []
        declared = declared if isinstance(declared, list) else [declared]
        if site.get('title') and not any(isinstance(d, dict) and d.get('type') == 'WebSite' for d in declared):
            declared = [*declared, {'type': 'WebSite', 'name': site['title'], 'url': '/', 'inLanguage': self._lang}]
        return declared

    def title(self, page: Dict[str, Any], site: Dict[str, Any]) -> str:
        """The title of the tab and of a result of a search: the page, then the site."""
        own, whole = str(page.get('title') or ''), str(site.get('title') or '')
        if not own or not whole or self.at_home() or whole.lower() in own.lower():
            return own or whole
        return f'{own} - {whole}'

    def social(self, page: Dict[str, Any], site: Dict[str, Any]) -> Dict[str, str]:
        """What a page says of itself to who shows a link to it, in the words of Open Graph."""
        image = page.get('image') or site.get('image')
        found = {'type': 'website', 'title': page.get('title') or site.get('title'),
                 'description': page.get('description'), 'site_name': site.get('title')}
        if self.address:
            found.update(url=self.address_here(), image=self.absolute(image) if image else None)
        return {key: str(value) for key, value in found.items() if value}

    def site_config(self) -> Dict[str, Any]:
        """site.yaml with what the frame draws validated: its `aside` and `frame`."""
        site = self.config(self._name)
        validator = self.validator()
        checked = validator.page({k: site[k] for k in ('aside', 'frame') if k in site})
        if validator.errors:
            raise SiteError('site.yaml:\n  ' + '\n  '.join(validator.errors))
        if 'aside' in checked:
            site['aside'] = checked['aside']
        return site
