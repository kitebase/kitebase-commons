"""
The CSS of the site, compiled by Tailwind from the templates that use it.

The classes are in the widgets and the frame of every plugin and of the site:
the CSS belongs to the application, which is the one that knows all of them.
Pages have none, they choose among the variants of the widgets. The tokens are
computed from the themes (themes.py), then come the `theme/base.css` of the
plugins and the site's `theme.css`. `build_css(app)` writes
`<folder>/assets/site.css`. Where there are many sites each has its own.

Tailwind is the `tailwindcss` program: KITEBASE_TAILWIND names it, else the one
on the PATH (the standalone binary, no Node needed), else the kitebase client's,
beside the application or beside the kitebase it runs on.
"""
import logging
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, List, Optional

import kitebase
from kitebase.commands import command
from website import themes
from website.engine import SiteError
from website.routes import choose, options, plugin_folders, sites_of, themes_of, widget_folders

log = logging.getLogger('kitebase')


def find_tailwind(app: Any) -> Path:
    named = os.environ.get('KITEBASE_TAILWIND') or shutil.which('tailwindcss')
    if named:
        return Path(named)
    # Beside the application, or beside the kitebase it runs on: a workstation has
    # the client next to both, or to the second only.
    library = Path(kitebase.__file__).resolve().parent
    # npm writes the program twice: Windows runs the .cmd, not the shell script.
    program = 'tailwindcss.cmd' if os.name == 'nt' else 'tailwindcss'
    for parent in [app.plugins.app_root, *app.plugins.app_root.parents, *library.parents]:
        candidate = parent / 'client' / 'node_modules' / '.bin' / program
        if candidate.exists():
            return candidate
    raise RuntimeError(
        "Tailwind was not found: install the standalone binary "
        "(https://tailwindcss.com/blog/standalone-cli) on the PATH, or name it with "
        "KITEBASE_TAILWIND=/path/to/tailwindcss")


def css_input(app: Any) -> str:
    folder = options(app)['folder']
    sources: List[Path] = [f for _, f in widget_folders(app)]
    sources += [f for _, f in plugin_folders(app, 'templates')]
    if (folder / 'templates').is_dir():
        sources.append(folder / 'templates')
    sheets = [f / 'base.css' for _, f in plugin_folders(app, 'theme') if (f / 'base.css').exists()]
    if (folder / 'theme.css').exists():
        sheets.append(folder / 'theme.css')
    lines = ['@import "tailwindcss" source(none);']
    lines += [f'@source "{s}";' for s in sources]
    lines += [f'@import "{s}";' for s in sheets]
    # After the imports, which CSS wants first.
    return '\n'.join(lines) + '\n' + themes.css(themes_of(app))


def build_css(app: Any, tailwind: Optional[Path] = None) -> Path:
    tailwind = tailwind or find_tailwind(app)
    for theme in themes_of(app).values():
        for warning in theme.warnings:
            log.warning("website: theme '%s': %s", theme.name, warning)
    out = options(app)['folder'] / 'assets' / 'site.css'
    out.parent.mkdir(parents=True, exist_ok=True)
    # Read from stdin, in the folder of the program: an npm install resolves
    # `tailwindcss` from there, wherever the application is.
    cwd = tailwind.parent.parent.parent if 'node_modules' in tailwind.parts else None
    subprocess.run([str(tailwind), '-i', '-', '-o', str(out), '--minify'],
                   input=css_input(app), encoding='utf-8', cwd=cwd, check=True)
    return out


def _arguments(parser: Any) -> None:
    parser.add_argument('--site', help='where there are many sites, the name of one; all of them without it')


@command('website-css', arguments=_arguments)
def website_css(app: Any, args: Any) -> str:
    """Compile the CSS of the site, after a new class or a changed theme."""
    sites = sites_of(app)
    written = []
    try:
        for name in [args.site] if args.site or sites is None else sites:
            with choose(app, name):
                written.append(build_css(app))
    except SiteError as e:
        raise SystemExit(str(e)) from e
    return '\n'.join(map(str, written))
