"""`kitebase run webslides-pdf <page>`: a presentation on paper, a slide to a page.

The page is drawn as an export draws it, with its pictures, in a folder that lives as long
as the command; the browser prints it from there, so no server has to be running. What a
visitor may not see is not printed.

The browser is Chrome, Chromium or Edge: the one KITEBASE_CHROME names, or the first found.
"""
import functools
import os
import secrets
import shutil
import subprocess
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import kitebase.context
from kitebase.commands import command

from website.engine import SiteError
from website.export import ASSETS, Export, static_site
from website.routes import choose, visitor

BROWSERS = ('google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'chrome', 'msedge',
            'microsoft-edge')
INSTALLED = ('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
             r'C:\Program Files\Google\Chrome\Application\chrome.exe',
             r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe')


def find_browser() -> str:
    named = os.environ.get('KITEBASE_CHROME')
    found = named or next(filter(None, map(shutil.which, BROWSERS)), None) \
        or next((p for p in INSTALLED if Path(p).is_file()), None)
    if not found:
        raise SiteError("no Chrome, Chromium or Edge was found to print with: "
                        "name one with KITEBASE_CHROME=/path/to/chrome")
    return found


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args: Any) -> None:
        pass


def draw(app: Any, name: str, folder: Path) -> str:
    """Write in `folder` the page and what it needs; its path there."""
    site = static_site(app, '/')
    if app.media._key is None:          # as the export does: no server signed anything here
        app.media.set_signing_key(secrets.token_hex(32))
    export = Export(app, site)
    with kitebase.context.use(visitor()):
        path = export.draw((name, ()))
    if path is None:
        raise SiteError(f"there is no page '{name}' that a visitor may see")
    if '<main class="slides' not in export.files[path].decode('utf-8'):
        raise SiteError(f"page '{name}' is no presentation: it wants `frame: slides`")
    assets = site.root / 'assets'
    for file in assets.rglob('*') if assets.is_dir() else []:
        if file.is_file():
            export.add(ASSETS + file.relative_to(assets).as_posix(), file)
    export.write(folder)
    return path.removesuffix('index.html')


def print_pdf(folder: Path, path: str, out: Path, details: bool = True) -> None:
    server = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=str(folder)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            # A profile of its own, or a Chrome already open would take the call and answer nothing.
            done = subprocess.run(
                [find_browser(), '--headless', '--disable-gpu', '--no-first-run', f'--user-data-dir={profile}',
                 '--no-pdf-header-footer', f'--print-to-pdf={out.resolve()}',
                 f'http://127.0.0.1:{server.server_port}/{path}{"" if details else "?details=no"}'],
                capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired as e:
        raise SiteError('the browser did not finish in two minutes') from e
    finally:
        server.shutdown()
        server.server_close()
    if done.returncode or not out.is_file():
        raise SiteError(f'the browser printed nothing: {done.stderr.strip()[-500:]}')


def _arguments(parser: Any) -> None:
    parser.add_argument('page', help='the page of the presentation, as in its address: slides/kitebase')
    parser.add_argument('out', nargs='?', help='the file to write; the last part of the page, .pdf, without it')
    parser.add_argument('--no-details', action='store_true', help='leave out the slides marked `detail`')
    parser.add_argument('--site', help='where there are many sites, the name of the one it is in')


@command('webslides-pdf', arguments=_arguments, database=True)
def webslides_pdf(app: Any, args: Any) -> str:
    """Print a presentation to a PDF, a slide to a page."""
    name = args.page.strip('/')
    out = Path(args.out or f"{name.split('/')[-1] or 'index'}.pdf")
    try:
        with choose(app, args.site), tempfile.TemporaryDirectory() as folder:
            path = draw(app, name, Path(folder))
            printed = Path(folder) / 'printed.pdf'
            print_pdf(Path(folder), path, printed, details=not args.no_details)
            shutil.copyfile(printed, out)
    except SiteError as e:
        raise SystemExit(f'Nothing printed: {e}') from e
    return str(out)
