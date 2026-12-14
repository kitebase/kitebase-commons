"""
The CSS of the site, compiled by Tailwind from the templates that use it.

The classes are in the widgets and the frame of every plugin and of the site,
and in the pages (the `class` escape hatch): the CSS belongs to the application, which is the one
that knows all of them. `build_css(app)` writes `<folder>/assets/site.css`.

Tailwind is the `tailwindcss` program: KITEBASE_TAILWIND names it, else the one
on the PATH (the standalone binary, no Node needed), else the client's in the
workspace beside the application.
"""
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, List, Optional

from website.routes import options, plugin_folders, widget_folders


def find_tailwind(app: Any) -> Path:
    named = os.environ.get('KITEBASE_TAILWIND') or shutil.which('tailwindcss')
    if named:
        return Path(named)
    for parent in [app.plugins.app_root, *app.plugins.app_root.parents]:
        candidate = parent / 'client' / 'node_modules' / '.bin' / 'tailwindcss'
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
    sources += [folder / sub for sub in ('pages', 'particles', 'templates') if (folder / sub).is_dir()]
    themes = [f / 'tokens.css' for _, f in plugin_folders(app, 'theme') if (f / 'tokens.css').exists()]
    if (folder / 'theme.css').exists():
        themes.append(folder / 'theme.css')
    lines = ['@import "tailwindcss" source(none);']
    lines += [f'@source "{s}";' for s in sources]
    lines += [f'@import "{t}";' for t in themes]
    return '\n'.join(lines) + '\n'


def build_css(app: Any, tailwind: Optional[Path] = None) -> Path:
    tailwind = tailwind or find_tailwind(app)
    out = options(app)['folder'] / 'assets' / 'site.css'
    out.parent.mkdir(parents=True, exist_ok=True)
    # Read from stdin, in the folder of the program: an npm install resolves
    # `tailwindcss` from there, wherever the application is.
    cwd = tailwind.parent.parent.parent if 'node_modules' in tailwind.parts else None
    subprocess.run([str(tailwind), '-i', '-', '-o', str(out), '--minify'],
                   input=css_input(app), text=True, cwd=cwd, check=True)
    return out
