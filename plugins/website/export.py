"""
The site as a folder of files, for any static host: what the visitor who has not
logged in sees, written once.

`export_site(app, out)` draws every page of the site's `pages/` and follows the
links it finds, as a reader would: that is how the page of each record, the
further pages of a list, the images and the scripts get there, with nothing to
declare. A page `about` is `about/index.html`, the second page of its list
`about/page/2/index.html`; an image is copied in the size it is shown, under a
name that holds a hash of its content, so no link expires.

What depends on who is looking has no place in a file: the pages the visitor may
not see and the login are left out and said, a widget with `viewer: true` and
what says `access: $user` or `$anonymous` are not drawn.

Nothing is written until every page has been drawn. Then only what changed is
written, and what an earlier export wrote and this one does not is removed: the
list of its own files is in `.website-export.json`, and a folder that holds
something else is refused.
"""
import hashlib
import json
import re
import secrets
from dataclasses import dataclass, field
from html import escape, unescape
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, quote, unquote, urlsplit

import kitebase.context
from kitebase.commands import command
from kitebase.media import sanitize_name, serve

from website import feed, search
from website.engine import PageNotFound, Site, SiteError
from website.review import Advice, review, told
from website.routes import ASSETS, FORMS, LOGIN_PAGE, SCRIPTS, build_site, choose, options, visitor

MANIFEST = '.website-export.json'
# In place of where the API is mounted: an address no page could have written.
MEDIA = 'media:'
# The attributes that hold an address, and the images of the CSS variables.
ADDRESS = re.compile(r'''(?P<before>\s(?P<name>href|src|poster|action|content|data-[\w-]+)=")(?P<value>[^"]*)(?=")'''
                     r'''|(?P<css>url\(')(?P<image>[^']*)(?=')''')

FACTS = re.compile(r'<script type="application/ld\+json">.*?</script>', re.S)
FACTS_MEDIA = re.compile(r'"' + MEDIA + r'[^"]*"')

# A page to draw: its name, and which page of which list ((), or ('page', 2)).
Key = Tuple[str, Tuple[Any, ...]]


@dataclass
class Report:
    pages: int = 0
    written: List[str] = field(default_factory=list)
    removed: List[str] = field(default_factory=list)
    unchanged: int = 0
    left_out: List[str] = field(default_factory=list)       # pages the visitor may not see
    warnings: List[str] = field(default_factory=list)
    advice: List[Advice] = field(default_factory=list)      # what website-review says

    def __str__(self) -> str:
        lines = [f"{self.pages} pages; {len(self.written)} files written, "
                 f"{self.unchanged} unchanged, {len(self.removed)} removed"]
        if self.left_out:
            lines.append(f"left out, not for the visitor: {', '.join(self.left_out)}")
        lines += [f"warning: {w}" for w in self.warnings]
        if self.advice:
            lines.append(f"{len(self.advice)} pieces of advice on the texts: website-review says them")
        return '\n'.join(lines)


class Export:
    """The pages reached and the files they need, all in memory until written."""

    def __init__(self, app: Any, site: Site) -> None:
        self.app = app
        self.site = site
        self.queue: List[Key] = []
        self.seen: Dict[Key, Optional[str]] = {}        # its path, None when there is no page
        self.files: Dict[str, Any] = {}                 # path -> bytes, or the Path to copy
        self.media: Dict[str, Optional[str]] = {}
        self.links: Dict[Key, List[str]] = {}           # the pages that lead to a key
        self.indexed: Dict[str, str] = {}               # the pages to find, and their HTML
        self.report = Report()

    def run(self) -> None:
        for name in self.site.loader.names():
            if self.draw((name, ())) is None:
                self.report.left_out.append(name)
        if not self.site.forms_at and (self.site.root / 'forms').is_dir():
            self.warn('the forms have nowhere to be sent: website: forms: url: is the address '
                      'of the site on the server that answers them')
        while self.queue:
            self.draw(self.queue.pop())
        for key, pages in self.links.items():
            if self.seen[key] is None:
                more = f' and {len(pages) - 1} more' if len(pages) > 1 else ''
                self.warn(f"{pages[0]}{more}: links to /{key[0]}, which is not in the export")
        if self.site.address:
            self.add(search.SITEMAP, search.sitemap(self.site, list(self.indexed)).encode('utf-8'))
        if not self.site.base:          # a robots.txt is read at the root of a domain only
            self.add(search.ROBOTS, search.robots(self.site).encode('utf-8'))
        self.look_over()
        assets = self.site.root / 'assets'
        for path in sorted(assets.rglob('*')) if assets.is_dir() else []:
            if path.is_file() and not any(p.startswith('.') for p in path.relative_to(assets).parts):
                self.add(ASSETS + path.relative_to(assets).as_posix(), path)

    def add(self, path: str, content: Any) -> None:
        if self.files.setdefault(path, content) != content:
            raise SiteError(f"export: two pages are both {path}")

    def warn(self, text: str) -> None:
        if text not in self.report.warnings:
            self.report.warnings.append(text)

    # ── Pages ────────────────────────────────────────────────────────────────

    @staticmethod
    def path_of(key: Key) -> str:
        name, turn = key
        if name == '404' and not turn:
            return '404.html'           # what static hosts answer when there is no file
        return '/'.join([p for p in (name, *map(str, turn)) if p] + ['index.html'])

    def draw(self, key: Key) -> Optional[str]:
        """Render a page, the first time it is met; its path, None when there is none."""
        if key in self.seen:
            return self.seen[key]
        self.seen[key] = None
        name, turn = key
        if name == LOGIN_PAGE:
            return None
        try:
            html = self.site.render(name, {turn[0]: str(turn[1])} if turn else {})
        except PageNotFound:
            return None
        if self.site.indexed and not turn and name != '404':
            self.indexed[name] = html
            self.report.advice += review(name, html, self.site.review, self.site.keyphrase)
        self.seen[key] = path = self.path_of(key)
        self.report.pages += 1
        self.add(path, self.relinked(html, name or 'index').encode('utf-8'))
        return path

    def look_over(self) -> None:
        """Say what makes a page hard to find, or hard to choose among the results."""
        def pages(names: List[str]) -> str:
            shown = ', '.join(f'/{n}' for n in sorted(names)[:5])
            return shown + (f' and {len(names) - 5} more' if len(names) > 5 else '')

        titles: Dict[str, List[str]] = {}
        for name, html in self.indexed.items():
            found = re.search(r'<title>(.*?)</title>', html, re.S)
            titles.setdefault(unescape(found.group(1)) if found else '', []).append(name)
        for text, mark in (('description, which a search shows under the title', '<meta name="description"'),
                           ('main heading', '<h1')):
            without = [name for name, html in self.indexed.items() if mark not in html]
            if without:
                self.warn(f'no {text}: {pages(without)}')
        for title, names in titles.items():
            if len(names) > 1:
                self.warn(f"the same title, '{title}': {pages(names)}")

    # ── Addresses ────────────────────────────────────────────────────────────

    def relinked(self, html: str, page: str) -> str:
        def one(m: 're.Match[str]') -> str:
            css = m.group('css')
            before, value = (css, m.group('image')) if css else (m.group('before'), m.group('value'))
            if m.group('name') == 'content':
                # The picture of the page, for who reads its head from outside
                copied = self.copied(unescape(value), page) if value.startswith(MEDIA) else None
                return before + (escape(self.site.whole(copied)) if copied else value)
            shown = bool(css) or m.group('name') in ('src', 'poster')
            return before + escape(self.address(unescape(value), page, shown))
        def told(m: 're.Match[str]') -> str:        # the pictures of schema_org
            return FACTS_MEDIA.sub(lambda p: f'"{self.site.whole(self.copied(json.loads(p.group(0)), page) or "")}"',
                                   m.group(0))
        return FACTS.sub(told, ADDRESS.sub(one, html))

    def address(self, url: str, page: str, shown: bool) -> str:
        """An address of the site as it is in the folder; any other as it was."""
        base = self.site.base
        # Where a form is sent is no page, on the host of the site as on another
        if self.site.forms_at and url.startswith(f'{self.site.forms_at}/{FORMS}'):
            return url
        if url.startswith(MEDIA):
            return self.copied(url, page) or ''
        if shown and re.match(r'(https?:)?//', url):
            self.warn(f"images of other sites stay there: {urlsplit(url).netloc}")
        if not url.startswith(f'{base}/') or url.startswith('//'):
            return url
        parts = urlsplit(url)
        path = unquote(parts.path[len(base) + 1:])
        anchor = f'#{parts.fragment}' if parts.fragment else ''
        if path.startswith(ASSETS):
            if not (self.site.root / 'assets' / path[len(ASSETS):]).is_file():
                self.warn(f"{page}: there is no file {path}")
            return url
        if path.startswith(SCRIPTS):
            script = self.site.script(path[len(SCRIPTS):-len('.js')])
            if script is not None:
                self.add(path, script)
            return url
        name = '/'.join(p for p in path.split('/') if p)
        if name.split('/')[-1] == feed.FILE:
            if name not in self.files:
                try:
                    found = self.site.feed(name.removesuffix(feed.FILE).strip('/'))
                except PageNotFound:
                    self.warn(f"{page}: links to /{name}, which is not in the export")
                    return url
                self.add(name, found.encode('utf-8'))
            return url
        turn = next(((k, int(v)) for k, v in parse_qsl(parts.query) if v.isdigit() and int(v) > 1), ())
        key: Key = ('' if name == 'index' else name.removesuffix('/index'), turn)
        self.links.setdefault(key, [])
        if page not in self.links[key]:
            self.links[key].append(page)
        if key not in self.seen:
            self.queue.append(key)
        folder = self.path_of(key).removesuffix('index.html')
        return f'{base}/{quote(folder)}{anchor}'

    def copied(self, url: str, page: str) -> Optional[str]:
        """Where a signed file of the application goes; its signature is checked as
        when it is asked for, so a page gets only what the data gave the visitor."""
        if url not in self.media:
            parts = urlsplit(url[len(MEDIA):])
            _, _, root, path = parts.path.split('/', 3)
            reply = serve(self.app.media, root, unquote(path), dict(parse_qsl(parts.query)))
            target = None
            if reply.path is None:
                self.warn(f"{page}: {unquote(path)}: {reply.message}")
            else:
                name = Path(sanitize_name(reply.path.name))
                digest = hashlib.sha256(reply.path.read_bytes()).hexdigest()[:10]
                target = f'_media/{name.stem}-{digest}{name.suffix}'
                # The same picture in two places of the archive is one file.
                self.files.setdefault(target, reply.path)
            self.media[url] = target and f'{self.site.base}/{target}'
        return self.media[url]

    # ── Writing ──────────────────────────────────────────────────────────────

    def write(self, out: Path) -> None:
        before = written_before(out)
        out.mkdir(parents=True, exist_ok=True)
        # Said first: an export cut short leaves files the next one knows about.
        manifest = out / MANIFEST
        manifest.write_text(json.dumps({'files': sorted({*before, *self.files})}, indent=1), encoding='utf-8')
        for path, content in self.files.items():
            target = out / path
            data = content.read_bytes() if isinstance(content, Path) else content
            if target.is_file() and target.read_bytes() == data:
                self.report.unchanged += 1
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            self.report.written.append(path)
        for path in sorted(before - set(self.files)):
            target = out / path
            if target.is_file():
                target.unlink()
                self.report.removed.append(path)
            for folder in target.parents:
                if folder == out or not folder.is_dir() or any(folder.iterdir()):
                    break
                folder.rmdir()
        manifest.write_text(json.dumps({'files': sorted(self.files)}, indent=1), encoding='utf-8')


def written_before(out: Path) -> set:
    """The files an earlier export left in the folder; a folder of someone else's is refused."""
    manifest = out / MANIFEST
    if not manifest.is_file():
        if out.exists() and (not out.is_dir() or any(out.iterdir())):
            raise SiteError(f"{out} holds something that is not an export of the site: "
                            f"name an empty folder, or a new one")
        return set()
    found = json.loads(manifest.read_text(encoding='utf-8'))['files']
    root = out.resolve()
    return {p for p in found if (out / p).resolve().is_relative_to(root)}


def base_path(where: str) -> str:
    """The path a site is served under, from that path or from its whole address:
    `/shop` for `shop`, `/shop/` and `https://example.com/shop`, '' for a root."""
    path = (urlsplit(where).path if '://' in where else where).strip('/')
    return f'/{path}' if path else ''


def published(url: str, base: Optional[str]) -> Tuple[str, str]:
    """Where the export is served, (path, whole address): `base`, a whole address or a
    path on the host of `url`, the address config.yaml says; `url` itself without one."""
    if base is None:
        return base_path(url), url
    if '://' in base:
        return base_path(base), base.rstrip('/')
    host = '/'.join(url.split('/')[:3])
    return base_path(base), host and host + base_path(base)


def export_site(app: Any, out: Any, base: Optional[str] = None) -> Report:
    """Write the site in the folder `out`, to be served at `base`: a path, '' the root of
    a domain, or a whole address; where `website: url:` says, unless it is given. The
    application is open, with its database; a page that cannot be built stops the
    export before anything is written."""
    out = Path(out)
    site = static_site(app, base)
    if out.resolve().is_relative_to(site.root.resolve()):
        raise SiteError(f"{out} is inside the folder of the site itself")
    written_before(out)
    export = drawn(app, site)
    export.write(out)
    return export.report


def review_site(app: Any) -> Report:
    """Draw the site as an export does and write nothing: its report, with the advice."""
    return drawn(app, static_site(app)).report


def static_site(app: Any, base: Optional[str] = None) -> Site:
    path, address = published(options(app)['url'], base)
    return build_site(app, path, MEDIA, static=True, address=address)


def drawn(app: Any, site: Site) -> Export:
    """The export of a site, all in memory."""
    if app.media._key is None:
        # No server signed anything here: what this key signs is read back below.
        app.media.set_signing_key(secrets.token_hex(32))
    export = Export(app, site)
    with kitebase.context.use(visitor()):
        export.run()
    return export


def _arguments(parser: Any) -> None:
    parser.add_argument('folder', help='a new folder, or one an export wrote')
    parser.add_argument('--base', help='where it will be served, when it is not where `website: url:` says: '
                             '/shop, or the whole address, https://example.com/shop')
    parser.add_argument('--site', help='where there are many sites, the name of the one to write')


@command('website-export', arguments=_arguments, database=True)
def website_export(app: Any, args: Any) -> Report:
    """Write the site as a folder of files, for a static host."""
    try:
        with choose(app, args.site):
            return export_site(app, args.folder, args.base)
    except SiteError as e:
        raise SystemExit(f'Nothing exported: {e}') from e


def _review_arguments(parser: Any) -> None:
    parser.add_argument('--site', help='where there are many sites, the name of the one to read')


@command('website-review', arguments=_review_arguments, database=True)
def website_review(app: Any, args: Any) -> str:
    """Say what to look at again in the texts of the site, and write nothing."""
    try:
        with choose(app, args.site):
            report = review_site(app)
    except SiteError as e:
        raise SystemExit(f'Nothing reviewed: {e}') from e
    lines = [f'warning: {w}' for w in report.warnings]
    if report.advice:
        lines.append(told(sorted(report.advice, key=lambda a: a.page)))
    return '\n'.join(lines) or f'{report.pages} pages, nothing to say'
