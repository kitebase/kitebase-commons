"""
The themes: tokens computed from a few values, and the rule that keeps the look
out of the pages.

What has to hold: a colour goes to OKLCH and back; the text on a colour, the
muted text and the links read (4.5 of contrast) whatever the brand, in light and
in dark; a colour written by hand wins and, if it cannot be read, is a warning;
a value that makes no sense is named and the theme goes on without it; a theme
extends another, a cycle is named, the site's own comes before the plugin's;
every theme writes the same tokens, so none keeps one of `default`; a theme
chooses the variant of a widget and the page still has the last word; the
themes of the plugin have no warnings; a template names no colour and its
`style=` only fills CSS variables.

    (cd commons/demo && uv run pytest -q ../plugins/website/tests)
"""
import re
import sys
from pathlib import Path

import pytest
import yaml

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN.parent))

from website import themes                                              # noqa: E402
from website.engine import Site, load_widgets                           # noqa: E402

WIDGETS = load_widgets([('website', PLUGIN / 'widgets')])


@pytest.fixture
def load(tmp_path):
    def make(files: dict, *more: Path) -> dict:
        for name, data in files.items():
            (tmp_path / f'{name}.yaml').write_text(
                data if isinstance(data, str) else yaml.safe_dump(data), encoding='utf-8')
        return themes.load_themes([tmp_path, *more], WIDGETS)
    return make


@pytest.mark.parametrize('color', ['#4f46e5', '#f59e0b', '#000000', '#ffffff', '#1f4e5f', '#00ff00'])
def test_a_colour_goes_to_oklch_and_back(color):
    assert themes.to_hex(*themes.to_oklch(color)) == color


def test_oklch_is_the_one_of_the_browsers():
    lightness, chroma, hue = themes.to_oklch('#ff0000')        # oklch(0.628 0.2577 29.23)
    assert (round(lightness, 3), round(chroma, 3), round(hue, 1)) == (0.628, 0.258, 29.2)


def test_a_colour_the_screen_cannot_show_keeps_its_lightness():
    assert themes.to_oklch(themes.to_hex(0.8, 0.4, 260))[0] == pytest.approx(0.8, abs=0.01)


@pytest.mark.parametrize('mode', ['light', 'dark'])
@pytest.mark.parametrize('brand', ['#ffe600', '#4f46e5', '#101010', '#f5f5f5', '#8f1d21', '#777777'])
def test_the_texts_read_whatever_the_brand(load, brand, mode):
    theme = load({'t': {'brand': brand, 'mode': mode}})['t']
    assert theme.warnings == []
    assert theme.colors()['primary'] == brand


def test_a_colour_by_hand_wins_and_is_checked(load):
    theme = load({'t': {'colors': {'surface': '#fffdf7', 'muted': '#dddddd'}}})['t']
    assert theme.colors()['surface'] == '#fffdf7'
    assert any('muted #dddddd on surface' in w for w in theme.warnings)


def test_a_value_that_makes_no_sense_is_named_and_left_out(load):
    theme = load({'t': {'brand': 'blue', 'density': 'huge', 'colour': 1, 'scale': 9,
                        'fonts': {'title': 'serif', 'body': 'x; } body {'},
                        'text': {'ui': {'case': 'shouting'}},
                        'defaults': {'card': {'elevation': 'sky', 'title': 'x'}, 'marquee': {}}}})['t']
    said = '\n'.join(theme.warnings)
    for name in ('brand:', 'density:', 'colour:', 'scale:', 'fonts.title:', 'fonts.body:', 'text.ui:',
                 'defaults.card.elevation:', 'defaults.card.title:', 'defaults.marquee:'):
        assert name in said
    assert theme.values['brand'] == themes.START['brand'] and theme.defaults == {}


def test_a_theme_extends_another(load):
    found = load({'a': {'brand': '#8f1d21', 'fonts': {'display': 'serif'}},
                  'b': {'extends': 'a', 'fonts': {'ui': 'mono'}}})
    assert found['b'].values['brand'] == '#8f1d21'
    assert found['b'].values['fonts'] == {'body': 'sans', 'mono': 'mono', 'display': 'serif', 'ui': 'mono'}
    assert 'ui' not in found['a'].values['fonts'] and 'display' not in themes.START['fonts']


def test_what_a_theme_extends_is_there_and_is_no_cycle(load):
    found = load({'a': {'extends': 'b'}, 'b': {'extends': 'a'}, 'c': {'extends': 'nobody'}})
    assert 'cycle' in '\n'.join(found['a'].warnings + found['b'].warnings)
    assert "no theme 'nobody'" in found['c'].warnings[0]


def test_the_theme_of_the_site_comes_before_the_plugin_s(load):
    found = load({'dusk': {'brand': '#00aa88'}}, PLUGIN / 'themes')
    assert found['dusk'].values['brand'] == '#00aa88' and 'gazette' in found


def test_the_themes_of_the_plugin_have_no_warnings(load):
    found = load({}, PLUGIN / 'themes')
    assert {name: t.warnings for name, t in found.items()} == {n: [] for n in found}


def test_every_theme_writes_every_token(load):
    found = load({}, PLUGIN / 'themes')
    assert len({tuple(t.tokens()) for t in found.values()}) == 1
    css = themes.css(found)
    assert '[data-theme="dusk"]' in css and '[data-theme="default"]' not in css
    # A shadow written as a value would be the same in every theme.
    assert '--shadow-floating: var(--lift-floating);' in css


def test_a_theme_chooses_the_variant_and_the_page_has_the_last_word(tmp_path):
    (tmp_path / 'pages').mkdir()
    (tmp_path / 'pages/index.yaml').write_text(yaml.safe_dump({'theme': 'plain', 'content': [
        {'type': 'card', 'title': 'a'}, {'type': 'card', 'title': 'b', 'elevation': 'raised'}]}), encoding='utf-8')
    (tmp_path / 'pages/lost.yaml').write_text(yaml.safe_dump({'theme': 'nobody', 'content': []}), encoding='utf-8')
    site = Site(tmp_path, WIDGETS, [PLUGIN / 'templates'],
                themes={'default': {}, 'plain': {'defaults': {'card': {'elevation': 'flat'}}}})
    page, _ = site.page('')
    assert [w['elevation'] for w in page['content']] == ['flat', 'raised']
    assert "no theme 'nobody'" in site.page('lost')[1][0]
    assert 'data-theme' not in site.render('lost')


# A colour or a letter decided in a template is one no theme can change.
DECIDED = re.compile(r'(?<!&)#[0-9a-f]{3,8}\b(?=[;"\s])|rgba?\(|\b(?:bg|text|border|from|to)-(?:black|white|(?!linear)[a-z]+-\d{2,3})\b'
                     r'|\bfont-(?:sans|serif|mono|medium|semibold|bold)\b|\bshadow-(?:xs|sm|md|lg|xl)\b')


@pytest.mark.parametrize('path', sorted([*PLUGIN.glob('widgets/*.*'), *PLUGIN.glob('templates/*.html')]),
                         ids=lambda p: p.name)
def test_a_widget_leaves_the_look_to_the_theme(path):
    text = path.read_text(encoding='utf-8')
    assert DECIDED.findall(text) == []
    for style in re.findall(r'style="((?:\{\{.*?\}\}|\{%.*?%\}|[^"])*)"', text):
        plain = re.sub(r'\{\{.*?\}\}|\{%.*?%\}', 'x', style)
        for declaration in filter(None, (d.strip(' x') for d in plain.split(';'))):
            assert declaration.startswith('--'), f'{declaration!r}: a decision, not a value'


# ── The frame ────────────────────────────────────────────────────────────────

@pytest.fixture
def framed(tmp_path):
    """The page `content` drawn with a frame, the menu and the links of a site."""
    def make(frame: dict, content: list, **site) -> str:
        (tmp_path / 'pages').mkdir(exist_ok=True)
        (tmp_path / 'pages/index.yaml').write_text(yaml.safe_dump({'content': content}), encoding='utf-8')
        (tmp_path / 'site.yaml').write_text(yaml.safe_dump({'title': 'Library', **site}), encoding='utf-8')
        return Site(tmp_path, WIDGETS, [PLUGIN / 'templates'], icons=[PLUGIN / 'icons'],
                    themes={'default': {'frame': frame}}).render('')
    return make


def header_of(html: str) -> str:
    return re.search(r'<header(?: data-site-header)? class="([^"]*)"', html).group(1)


def test_a_theme_chooses_the_frame_and_a_wrong_choice_is_named(load):
    found = load({'a': {'frame': {'header': 'side', 'nav': 'pills'}},
                  'b': {'extends': 'a', 'frame': {'nav': 'neon', 'logo': 'x', 'footer': ['columns']}}})
    assert found['b'].frame == {'header': 'side', 'nav': 'pills'}
    said = '\n'.join(found['b'].warnings)
    assert 'frame.nav:' in said and 'frame.logo:' in said and 'frame.footer:' in said


def test_a_site_with_a_logo_shows_it_beside_its_title(framed):
    html = framed({}, [], logo='/_assets/mark.svg')
    assert re.search(r'<img src="[^"]*_assets/mark\.svg" alt=""[^>]*>Library</a>', html)
    assert '<img' not in framed({}, [])


def test_the_header_lies_on_the_hero_only_when_the_page_opens_with_its_image(framed):
    hero = {'type': 'hero', 'title': 'a', 'image': '/a.jpg'}
    assert 'absolute' in header_of(framed({'header': 'overlay'}, [hero]))
    for content in ([], [{'type': 'hero', 'title': 'a'}], [{'type': 'card', 'title': 'a'}, hero],
                    [{**hero, 'access': 'Loan.read'}]):
        # White on the page would not be read.
        assert 'absolute' not in header_of(framed({'header': 'overlay'}, content))


def test_the_menu_is_written_once_and_names_the_current_page(framed):
    html = framed({}, [], nav=[{'label': 'Home', 'href': '/'}, {'label': 'Events', 'href': '/events'}])
    assert html.count('>Events</a>') == 1
    assert re.findall(r'aria-current="page"[^>]*>(\w+)', html) == ['Home']
    assert 'popovertarget="site-menu"' in html and 'id="site-menu" popover' in html


@pytest.mark.parametrize('footer', ['minimal', 'columns'])
def test_no_footer_loses_a_link_nor_shows_a_refused_one(framed, footer):
    html = framed({'footer': footer}, [], footer_links=[
        {'label': 'Online', 'children': [{'label': 'Catalog', 'href': '/catalog'},
                                         {'label': 'Loans', 'href': '/loans', 'access': 'Loan.read'}]},
        {'label': 'Privacy', 'href': '/privacy'}])
    assert '>Catalog</a>' in html and '>Privacy</a>' in html and 'Loans' not in html


# ── The rhythm ───────────────────────────────────────────────────────────────

@pytest.fixture
def tied(tmp_path):
    """(tone, rhythm) of each band of a page: a tone, an image, or None for neither."""
    def make(rhythm: dict, bands: list) -> list:
        def band(b):
            if isinstance(b, dict):
                return b
            return {'type': 'section', **({'image': b} if b and '/' in b else {'tone': b} if b else {})}
        (tmp_path / 'pages').mkdir(exist_ok=True)
        (tmp_path / 'pages/index.yaml').write_text(
            yaml.safe_dump({'content': [band(b) for b in bands]}), encoding='utf-8')
        site = Site(tmp_path, WIDGETS, [PLUGIN / 'templates'], themes={'default': {'rhythm': rhythm}})
        site.render('')
        return [(w.get('tone'), w.get('rhythm', '').split()) for w in site.page('')[0]['content']]
    return make


def test_the_tones_alternate_around_those_the_page_wrote(tied):
    tones = lambda bands: [t for t, _ in tied({'alternate': ['surface', 'muted']}, bands)]
    assert tones([None, None, None]) == ['surface', 'muted', 'surface']
    assert tones(['muted', None, None]) == ['muted', 'surface', 'muted']
    assert tones(['none', None]) == ['none', 'muted']
    assert tones([None, 'primary', None]) == ['surface', 'primary', 'muted']


@pytest.mark.parametrize('join, classes', [('merge', ['site-joined']), ('space', []), ('line', ['site-ruled'])])
def test_two_bands_of_one_tone_are_joined(tied, join, classes):
    assert [c for _, c in tied({'join': join}, ['none', 'surface', 'muted'])] == [[], classes, []]


def test_the_band_of_one_colour_draws_the_edge_and_the_other_makes_room(tied):
    up, down = ['site-edge-up', 'site-edge-wave'], ['site-edge-down', 'site-edge-wave']
    classes = [c for _, c in tied({'edge': 'wave'}, [{'type': 'hero'}, 'surface', '/a.jpg', '/b.jpg', 'muted'])]
    assert classes == [['site-room-bottom'], up + down, ['site-room-top'], ['site-room-bottom'], up]


def test_what_is_not_drawn_and_what_is_no_band_tie_nothing(tied):
    hidden = {'type': 'section', 'tone': 'muted', 'access': 'Loan.read'}
    assert tied({}, ['surface', hidden, 'surface'])[2][1] == ['site-joined']
    assert tied({}, ['surface', {'type': 'card'}, 'surface'])[2][1] == []


def test_a_wrong_rhythm_is_named(load):
    theme = load({'t': {'rhythm': {'alternate': ['pink'], 'edge': 'zigzag', 'join': 'line', 'beat': 1}}})['t']
    assert theme.rhythm == {'join': 'line'}
    assert all(f'rhythm.{k}:' in '\n'.join(theme.warnings) for k in ('alternate', 'edge', 'beat'))


# ── What follows the scroll ──────────────────────────────────────────────────

def test_the_script_of_the_header_is_there_only_where_it_does_something(framed):
    hero = {'type': 'hero', 'title': 'a', 'image': '/a.jpg'}
    assert '_frame.js' not in framed({}, [hero], nav=[{'label': 'Events', 'href': '/events'}])
    assert '_frame.js' in framed({'header': 'overlay'}, [hero])
    assert '_frame.js' in framed({}, [], nav=[{'label': 'Us', 'href': '/#us'}])


def test_a_menu_at_the_side_opens_the_group_of_the_page(framed):
    nav = [{'label': 'Here', 'children': [{'label': 'Us', 'href': '/#us'}]},
           {'label': 'There', 'children': [{'label': 'Events', 'href': '/events'}]}]
    assert framed({'header': 'side'}, [], nav=nav).count('<details class="site-nav" open>') == 1
    assert '<details class="site-nav" open>' not in framed({}, [], nav=nav)


def test_a_hero_may_fill_the_screen(framed):
    assert 'min-h-svh' in framed({}, [{'type': 'hero', 'size': 'screen'}])
    assert 'min-h-svh' not in framed({}, [{'type': 'hero'}])
