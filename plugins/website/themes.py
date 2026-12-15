"""
The themes of a site: a few values in YAML, and the tokens computed from them.

A theme is `<name>.yaml` in a `themes/` folder of any plugin, or of the site,
whose own come first. It says how every widget looks and no widget knows its
name: a widget names roles (`role-display`, `bg-surface`, `shadow-raised`), the
theme decides what a role looks like. `css()` writes the tokens of every theme,
which `website-css` compiles with the classes of the widgets.

    extends: default         # the theme this one starts from
    mode: light              # light | dark: which end of the neutrals is the page
    brand: "#4f46e5"         # primary, the links, the text on them
    accent: "#9333ea"        # without it, the hue opposite to the brand
    neutral: slate           # NEUTRALS, or a colour whose hue tints the greys
    fonts: {body: sans, display: serif, heading: ..., ui: ..., mono: ...}
    text:                    # how a role of text is set, its size aside
      display: {weight: 700, leading: 1.1, tracking: -0.02, case: none, style: normal}
    scale: 1.25              # the ratio between two sizes of text
    density: normal          # compact | normal | airy: every space
    shape: round             # sharp | soft | round: every corner
    depth: soft              # flat | soft | strong: every shadow
    width: normal            # narrow | normal | wide | full: how far the content goes
    veil: 0.5                # how dark an image gets under a text
    colors: {surface: "#fffdf8"}     # a colour written by hand, over the computed
    frame: {header: sticky, nav: plain}   # header, menu and footer: templates/_frame.yaml
    rhythm: {alternate: [surface, muted], join: merge, edge: wave}   # engine.rhythm()
    defaults: {card: {elevation: flat}}   # what a widget does when a page says nothing

The colours are computed in OKLCH, where the same lightness looks equally light
at any hue. Nothing here stops a site: a value that cannot be read, and a pair
of colours too close to be read one on the other, is a warning of the theme.
"""
import copy
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import yaml

from kitebase.utils import deep_merge

from website.engine import EDGES, FRAME, JOINS

DEFAULT = 'default'
NAME = re.compile(r'^[a-z0-9][a-z0-9_-]*$')
HEX = re.compile(r'^#[0-9a-fA-F]{6}$')

# Hue and chroma of the greys.
NEUTRALS = {'grey': (0, 0.0), 'slate': (257, 0.03), 'stone': (70, 0.012), 'sand': (85, 0.025),
            'olive': (125, 0.018)}
# Fonts that are on the reader's machine: nothing to download, no third party.
FONTS = {
    'sans': 'system-ui, sans-serif',
    'grotesque': '"Helvetica Neue", Arial, "Liberation Sans", sans-serif',
    'geometric': 'Avenir, Montserrat, Corbel, "URW Gothic", sans-serif',
    'humanist': 'Seravek, "Gill Sans Nova", Ubuntu, Calibri, "DejaVu Sans", sans-serif',
    'serif': 'Charter, "Bitstream Charter", Cambria, "Liberation Serif", serif',
    'oldstyle': '"Iowan Old Style", "Palatino Linotype", "URW Palladio L", P052, serif',
    'slab': 'Rockwell, "Rockwell Nova", "Roboto Slab", "DejaVu Serif", serif',
    'mono': 'ui-monospace, "Cascadia Code", Menlo, Consolas, "DejaVu Sans Mono", monospace',
}
ROLES = ('display', 'heading', 'body', 'ui', 'mono')
# The role a family comes from when the theme does not name its own.
FAMILY_FROM = {'heading': 'display', 'display': 'body', 'ui': 'body'}
TEXT: Dict[str, Dict[str, Any]] = {
    'display': {'weight': 700, 'leading': 1.1, 'tracking': -0.02, 'case': 'none', 'style': 'normal'},
    'heading': {'weight': 600, 'leading': 1.25, 'tracking': 0, 'case': 'none', 'style': 'normal'},
    'body': {'weight': 400, 'leading': 1.6, 'tracking': 0, 'case': 'none', 'style': 'normal'},
    'ui': {'weight': 500, 'leading': 1.4, 'tracking': 0, 'case': 'none', 'style': 'normal'},
    'mono': {'weight': 400, 'leading': 1.5, 'tracking': 0, 'case': 'none', 'style': 'normal'},
}
CHOICES = {
    'mode': ('light', 'dark'), 'density': ('compact', 'normal', 'airy'),
    'shape': ('sharp', 'soft', 'round'), 'depth': ('flat', 'soft', 'strong'),
    'width': ('narrow', 'normal', 'wide', 'full'),
}
TEXT_CHOICES = {'case': ('none', 'uppercase', 'lowercase', 'capitalize'),
                'style': ('normal', 'italic')}
START: Dict[str, Any] = {
    'mode': 'light', 'brand': '#4f46e5', 'neutral': 'slate', 'fonts': {'body': 'sans', 'mono': 'mono'},
    'scale': 1.25, 'density': 'normal', 'shape': 'round', 'depth': 'soft',
    'width': 'normal', 'veil': 0.5,
}
KEYS = {*START, 'accent', 'text', 'colors', 'defaults', 'frame', 'rhythm', 'extends'}
COLORS = ('primary', 'on-primary', 'accent', 'on-accent', 'link', 'surface', 'surface-muted',
          'fg', 'muted', 'border', 'danger', 'on-image')

SPACING = {'compact': 0.22, 'normal': 0.25, 'airy': 0.285}          # rem, one step
RADII = {'sharp': (0, 0, 0, '0rem'), 'soft': (0, 0.375, 0.75, '0.375rem'),
         'round': (0, 1, 1.5, '9999px')}                            # sharp, soft, round, control
# The width of a page to read, and of a wide band.
WIDTHS = {'narrow': ('44rem', '64rem'), 'normal': ('56rem', '80rem'), 'wide': ('68rem', '96rem'),
          'full': ('80rem', '100%')}
TONES = ('surface', 'muted', 'primary', 'accent')
# Sizes of text as powers of `scale`; the small ones are fixed, to stay readable.
SIZES = {'lg': 0.5, 'xl': 1, '2xl': 2, '3xl': 3, '4xl': 4, '5xl': 5}
NARROW, WIDE = 22.5, 80             # rem: the screens between which a size grows


# ── Colours ──────────────────────────────────────────────────────────────────

def _linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _rgb(color: str) -> List[float]:
    return [_linear(int(color[i:i + 2], 16) / 255) for i in (1, 3, 5)]


def to_oklch(color: str) -> Tuple[float, float, float]:
    """(lightness 0-1, chroma, hue in degrees) of `#rrggbb`."""
    r, g, b = _rgb(color)
    l = math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    m = math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    s = math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    a = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
    bb = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            math.hypot(a, bb), math.degrees(math.atan2(bb, a)) % 360)


def to_hex(lightness: float, chroma: float, hue: float) -> str:
    """`#rrggbb` of a colour in OKLCH; one the screen cannot show loses chroma,
    never lightness or hue."""
    lightness = min(1.0, max(0.0, lightness))

    def rgb(c: float) -> List[float]:
        a, b = c * math.cos(math.radians(hue)), c * math.sin(math.radians(hue))
        l = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
        m = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
        s = (lightness - 0.0894841775 * a - 1.2914855480 * b) ** 3
        return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
                -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
                -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s]

    def shown(c: float) -> bool:
        return all(-0.0005 <= v <= 1.0005 for v in rgb(c))

    if not shown(chroma):
        low, high = 0.0, chroma
        for _ in range(20):
            middle = (low + high) / 2
            low, high = (middle, high) if shown(middle) else (low, middle)
        chroma = low
    out = []
    for v in rgb(chroma):
        v = min(1.0, max(0.0, v))
        out.append(round(255 * (12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055)))
    return '#' + ''.join(f'{v:02x}' for v in out)


def contrast(a: str, b: str) -> float:
    """The contrast ratio of WCAG, 1 to 21; a text asks for 4.5."""
    light, dark = sorted((0.2126 * r + 0.7152 * g + 0.0722 * bl for r, g, bl in (_rgb(a), _rgb(b))),
                         reverse=True)
    return (light + 0.05) / (dark + 0.05)


def _on(color: str, ink: str) -> str:
    """The text over a colour: white or the ink of the theme, black when neither reads."""
    best = max(('#ffffff', ink), key=lambda c: contrast(color, c))
    return best if contrast(color, best) >= 4.5 else '#000000'


def _readable(color: str, on: List[str]) -> str:
    """This colour moved in lightness until it reads as a text on every one of `on`."""
    lightness, chroma, hue = to_oklch(color)
    step = -0.01 if to_oklch(on[0])[0] > 0.5 else 0.01
    while any(contrast(color, c) < 4.5 for c in on) and 0 < lightness < 1:
        lightness += step
        color = to_hex(lightness, chroma, hue)
    return color


# ── A theme ──────────────────────────────────────────────────────────────────

@dataclass
class Theme:
    name: str
    values: Dict[str, Any]
    defaults: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)
    frame: Dict[str, str] = field(default_factory=dict)
    rhythm: Dict[str, Any] = field(default_factory=dict)

    def colors(self) -> Dict[str, str]:
        v = self.values
        if v['neutral'] in NEUTRALS:
            hue, tint = NEUTRALS[v['neutral']]
        else:
            _, chroma, hue = to_oklch(v['neutral'])
            tint = min(chroma, 0.03)
        dark = v['mode'] == 'dark'

        def grey(lightness: float, share: float) -> str:
            return to_hex(lightness, tint * share, hue)

        ink = grey(0.2, 0.8)
        out = {'surface': ink, 'surface-muted': grey(0.26, 0.8), 'border': grey(0.39, 0.8),
               'fg': grey(0.96, 0.2), 'muted': grey(0.74, 0.5)} if dark else \
              {'surface': '#ffffff', 'surface-muted': grey(0.967, 0.25), 'border': grey(0.92, 0.4),
               'fg': ink, 'muted': grey(0.46, 1)}
        pinned = v.get('colors') or {}
        out.update({k: c for k, c in pinned.items() if k in out})

        brand = pinned.get('primary', v['brand'])
        lightness, chroma, hue = to_oklch(brand)
        accent = pinned.get('accent') or v.get('accent') or to_hex(lightness, chroma, (hue + 180) % 360)
        out.update({'primary': brand, 'on-primary': _on(brand, ink),
                    'accent': accent, 'on-accent': _on(accent, ink),
                    'link': _readable(brand, [out['surface'], out['surface-muted']]),
                    'danger': _readable('#dc2626', [out['surface'], out['surface-muted']]),
                    'on-image': '#ffffff'})
        out.update(pinned)
        return out

    def check(self) -> None:
        """Warn about the pairs a reader would not tell apart."""
        c = self.colors()
        for text, behind in (('fg', 'surface'), ('fg', 'surface-muted'), ('muted', 'surface'),
                             ('muted', 'surface-muted'), ('link', 'surface'), ('danger', 'surface'),
                             ('on-primary', 'primary'), ('on-accent', 'accent')):
            ratio = contrast(c[text], c[behind])
            if ratio < 4.5:
                self.warnings.append(f"colors: {text} {c[text]} on {behind} {c[behind]} has a "
                                     f"contrast of {ratio:.1f}, a text asks for 4.5")

    def tokens(self) -> Dict[str, str]:
        """Every token, as the CSS variable it is."""
        v = self.values
        out = {f'color-{k}': c for k, c in self.colors().items()}
        out['color-veil'] = f"rgb(0 0 0 / {v['veil']})"
        out['color-scrim'] = 'rgb(0 0 0 / 0.8)'

        for role in ROLES:
            source = role
            while source not in v['fonts'] and source in FAMILY_FROM:
                source = FAMILY_FROM[source]
            family = v['fonts'].get(source) or ('mono' if role == 'mono' else 'sans')
            out[f'{role}-font'] = FONTS.get(family, family)
            for key, value in {**TEXT[role], **(v.get('text') or {}).get(role, {})}.items():
                out[f'{role}-{key}'] = f'{value}em' if key == 'tracking' else str(value)

        # Each size grows with the screen, up to its power of the ratio; on a
        # phone the ratio is gentler, or the titles would fill it.
        wide, narrow = v['scale'], 1 + (v['scale'] - 1) * 0.6
        for name, power in SIZES.items():
            low, high = narrow ** power, wide ** power
            slope = (high - low) / (WIDE - NARROW)
            out[f'text-{name}'] = (f'clamp({low:.3f}rem, {low - slope * NARROW:.3f}rem + '
                                   f'{slope * 100:.3f}vw, {high:.3f}rem)')

        out['spacing'] = f"{SPACING[v['density']]}rem"
        out['container-page'], out['container-wide'] = WIDTHS[v['width']]
        sharp, soft, round_, control = RADII[v['shape']]
        out.update({'radius-sharp': f'{sharp}rem', 'radius-soft': f'{soft}rem',
                    'radius-round': f'{round_}rem', 'radius-control': control})
        # The deeper the page, the darker the shadow it takes to be seen.
        ink = {'flat': 0, 'soft': 0.16, 'strong': 0.3}[v['depth']] * (2 if v['mode'] == 'dark' else 1)
        for name, (y, blur, spread, share) in {'raised': (1, 3, 0, 0.6), 'lifted': (6, 14, -4, 1),
                                               'floating': (18, 40, -12, 1.6)}.items():
            out[f'lift-{name}'] = (f'0 {y}px {blur}px {spread}px rgb(0 0 0 / {ink * share:.2f})'
                                   if ink else '0 0 #0000')
        return out


# ── Reading them ─────────────────────────────────────────────────────────────

def _checked(raw: Dict[str, Any], warn: Callable[[str], None]) -> Dict[str, Any]:
    """The values of a theme that can be used; each of the others said and dropped."""
    out: Dict[str, Any] = {}

    def is_hex(value: Any) -> bool:
        return isinstance(value, str) and bool(HEX.match(value))

    def is_number(value: Any, low: float, high: float) -> bool:
        return isinstance(value, (int, float)) and not isinstance(value, bool) and low <= value <= high

    for key, value in raw.items():
        if key not in KEYS:
            warn(f"{key}: not a key of a theme ({', '.join(sorted(KEYS))})")
        elif key in CHOICES and value not in CHOICES[key]:
            warn(f"{key}: {value!r} is not one of {', '.join(CHOICES[key])}")
        elif key in ('brand', 'accent') and not is_hex(value):
            warn(f'{key}: a colour as "#4f46e5" (the quotes are needed), not {value!r}')
        elif key == 'neutral' and not (value in NEUTRALS if isinstance(value, str) and
                                       not is_hex(value) else is_hex(value)):
            warn(f"neutral: {', '.join(NEUTRALS)} or a colour as \"#8a7a66\", not {value!r}")
        elif key == 'scale' and not is_number(value, 1, 1.7):
            warn(f"scale: a ratio between 1 and 1.7, not {value!r}")
        elif key == 'veil' and not is_number(value, 0, 1):
            warn(f"veil: between 0 and 1, not {value!r}")
        elif key in ('fonts', 'text', 'colors', 'defaults', 'frame', 'rhythm') and not isinstance(value, dict):
            warn(f"{key}: a mapping, not {value!r}")
        else:
            out[key] = value

    def keep(key: str, known: Any, good: Callable[[str, Any], Optional[str]]) -> None:
        kept = {}
        for name, value in (out.get(key) or {}).items():
            problem = f"not one of {', '.join(known)}" if name not in known else good(name, value)
            if problem:
                warn(f"{key}.{name}: {problem}")
            else:
                kept[name] = value
        if key in out:
            out[key] = kept

    def setting(role: str, value: Any) -> Optional[str]:
        if not isinstance(value, dict):
            return f"a mapping, not {value!r}"
        for name, v in value.items():
            if name not in TEXT[role]:
                return f"{name} is not one of {', '.join(TEXT[role])}"
            if name in TEXT_CHOICES and v not in TEXT_CHOICES[name]:
                return f"{name}: {v!r} is not one of {', '.join(TEXT_CHOICES[name])}"
            if name not in TEXT_CHOICES and not is_number(v, -1, 1000):
                return f"{name}: a number, not {v!r}"
        return None

    def tie(name: str, value: Any) -> Optional[str]:
        if name == 'alternate':
            good = isinstance(value, list) and all(t in TONES for t in value)
            return None if good else f"a list of {', '.join(TONES)}, not {value!r}"
        known = JOINS if name == 'join' else EDGES
        return None if value in known else f"{value!r} is not one of {', '.join(known)}"

    # A family goes into the CSS as it is: what would close the declaration is refused.
    keep('fonts', ROLES, lambda _, f: None if isinstance(f, str) and f and not re.search(r'[;{}<]', f)
         else f"a family, or one of {', '.join(FONTS)}, not {f!r}")
    keep('colors', COLORS, lambda _, c: None if is_hex(c) else f'a colour as "#4f46e5", not {c!r}')
    keep('text', ROLES, setting)
    keep('rhythm', ('alternate', 'join', 'edge'), tie)
    keep('frame', FRAME, lambda name, c: None if c in list(FRAME[name].options or {})
         else f"{c!r} is not one of {', '.join(FRAME[name].options or {})}")
    return out


def _defaults(raw: Dict[str, Any], widgets: Dict[str, Any],
              warn: Callable[[str], None]) -> Dict[str, Dict[str, Any]]:
    """The defaults of the widgets that exist, for their properties that have a look."""
    out: Dict[str, Dict[str, Any]] = {}
    for kind, values in raw.items():
        spec = widgets.get(kind)
        if spec is None or not isinstance(values, dict):
            warn(f"defaults.{kind}: " + ("no such widget" if spec is None else "a mapping"))
            continue
        for name, value in values.items():
            prop = spec.props.get(name)
            if prop is None or prop.type != 'select':
                known = ', '.join(p.name for p in spec.props.values() if p.type == 'select')
                warn(f"defaults.{kind}.{name}: not a variant of {kind} ({known or 'it has none'})")
            elif value not in prop.options:
                warn(f"defaults.{kind}.{name}: {value!r} is not one of {', '.join(prop.options)}")
            else:
                out.setdefault(kind, {})[name] = value
    return out


def load_themes(folders: List[Path], widgets: Dict[str, Any]) -> Dict[str, Theme]:
    """The themes by name; the first folder that has a name wins."""
    files: Dict[str, Path] = {}
    for folder in folders:
        for path in sorted(folder.glob('*.yaml')):
            files.setdefault(path.stem, path)

    raws: Dict[str, Any] = {}
    broken: Dict[str, List[str]] = {}
    for name, path in files.items():
        try:
            raws[name] = yaml.safe_load(path.read_text(encoding='utf-8')) or {}
            if not isinstance(raws[name], dict):
                raise ValueError("a theme is a mapping")
        except (yaml.YAMLError, ValueError) as e:
            raws[name] = {}
            broken[name] = [str(e)]

    def merged(name: str, warn: Callable[[str], None], chain: Callable[[str], None],
               seen: Tuple[str, ...] = ()) -> Dict[str, Any]:
        own = dict(raws[name])
        parent = own.pop('extends', None)
        if parent is None:
            return _checked(own, warn)
        if parent not in raws or parent in seen + (name,):
            chain(f"extends: {'a cycle through' if parent in raws else 'no theme'} {parent!r}")
            return _checked(own, warn)
        # A wrong value of the parent is said once, by the parent; a broken chain
        # by every theme that hangs from it.
        base = merged(parent, lambda _: None, chain, seen + (name,))
        deep_merge(base, _checked(own, warn))
        return base

    themes: Dict[str, Theme] = {}
    for name in files:
        warnings = broken.get(name, [])
        if not NAME.match(name):
            warnings.append("a name is lowercase letters, digits, - and _")
        values = merged(name, warnings.append, warnings.append)
        defaults = _defaults(values.pop('defaults', {}), widgets, warnings.append)
        frame, rhythm = values.pop('frame', {}), values.pop('rhythm', {})
        full = copy.deepcopy(START)
        deep_merge(full, values)
        themes[name] = Theme(name, full, defaults, warnings, frame, rhythm)
        themes[name].check()
    if DEFAULT not in themes:
        themes[DEFAULT] = Theme(DEFAULT, copy.deepcopy(START))
    return themes


# ── Writing them ─────────────────────────────────────────────────────────────

def css(themes: Dict[str, Theme]) -> str:
    """The tokens of `default` as the theme of Tailwind, those of the others under
    `[data-theme]`, and the utilities of the roles."""
    def lines(tokens: Dict[str, str]) -> str:
        return ''.join(f'  --{k}: {v};\n' for k, v in tokens.items())

    def scheme(theme: Theme) -> str:
        return f"  color-scheme: {theme.values['mode']};\n"

    # A token is a class of Tailwind when its first word is a namespace of Tailwind;
    # the rest is read by the utilities below.
    named = ('color-', 'text-', 'radius-', 'container-', 'spacing')
    base = themes[DEFAULT].tokens()
    out = '@theme {\n' + lines({k: v for k, v in base.items() if k.startswith(named)})
    # Tailwind writes the value of a shadow into the class: a variable there is
    # what lets each theme have its own.
    out += lines({f'shadow-{n}': f'var(--lift-{n})' for n in ('raised', 'lifted', 'floating')}) + '}\n'
    out += ':root {\n' + scheme(themes[DEFAULT]) + \
        lines({k: v for k, v in base.items() if not k.startswith(named)}) + '}\n'
    for name, theme in sorted(themes.items()):
        if name != DEFAULT and NAME.match(name):
            out += f'[data-theme="{name}"] {{\n' + scheme(theme) + lines(theme.tokens()) + '}\n'
    for role in ROLES:
        # --tw-leading is what a size of text takes its line height from.
        out += (f'@utility role-{role} {{\n'
                f'  font-family: var(--{role}-font);\n  font-weight: var(--{role}-weight);\n'
                f'  font-style: var(--{role}-style);\n  letter-spacing: var(--{role}-tracking);\n'
                f'  text-transform: var(--{role}-case);\n  --tw-leading: var(--{role}-leading);\n'
                f'  line-height: var(--{role}-leading);\n}}\n')
    return out
