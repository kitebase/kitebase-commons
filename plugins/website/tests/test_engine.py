"""
The site engine without an application: pages in a temporary folder, the
plugin's own widgets and frame.

What has to hold: `extends` merges the parent under the page and a cycle is
named; `disabled` goes before anything expands, so a parked branch costs
nothing; an `include` brings its particle with `with:` merged on top, a list
particle splices in, a cycle is named; validation applies defaults, falls back
on an unknown variant with a warning, refuses an unknown widget or a missing
required field with the path; a base `_name` and a path outside pages/ are not
pages; the registry refuses a second widget of a type unless it `replaces`;
links hang from the base, in the widgets and in markdown; text is escaped.
Every widget's example renders with no error and no warning: the catalog shows
them. An icon is known or refused, the site's own over the plugin's; a widget
built on another gets the other's defaults; `uid` names are unique in a page.
A page loads the scripts of the widgets it uses and no other, nested ones too.

    (cd server && uv run pytest -q ../commons/plugins/website/tests)
"""
import sys
from pathlib import Path

import pytest
import yaml

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN.parent))

from website.engine import PageNotFound, Site, SiteError, Validator, load_widgets  # noqa: E402

WIDGETS = [('website', PLUGIN / 'widgets')]


def write(root: Path, files: dict) -> None:
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else yaml.safe_dump(data), encoding='utf-8')


@pytest.fixture
def site(tmp_path):
    def make(files: dict, widgets=None, base='/site') -> Site:
        write(tmp_path, files)
        return Site(tmp_path, load_widgets(widgets or WIDGETS), [PLUGIN / 'templates'], base,
                    [tmp_path / 'icons', PLUGIN / 'icons'])
    return make


TEXT = {'type': 'richtext', 'text': 'Hello'}


# ── Phase 1 ──────────────────────────────────────────────────────────────────

def test_extends_merges_the_parent_under_the_page(site):
    s = site({'pages/index.yaml': {'title': 'Home', 'content': [TEXT]},
              'pages/dusk.yaml': {'extends': 'index', 'title': 'Dusk', 'theme': 'dusk'}})
    page, _ = s.page('dusk')
    assert page['title'] == 'Dusk' and page['theme'] == 'dusk'
    assert page['content'][0]['text'] == 'Hello'
    assert 'data-theme="dusk"' in s.render('dusk')


def test_a_base_is_extended_and_never_served(site):
    s = site({'pages/_base.yaml': {'theme': 'dusk'},
              'pages/post.yaml': {'extends': '_base', 'content': [TEXT]}})
    assert s.page('post')[0]['theme'] == 'dusk'
    with pytest.raises(PageNotFound):
        s.page('_base')


def test_an_extends_cycle_is_named(site):
    s = site({'pages/a.yaml': {'extends': 'b'}, 'pages/b.yaml': {'extends': 'a'}})
    with pytest.raises(SiteError, match='a -> b -> a'):
        s.page('a')


def test_disabled_goes_before_includes_expand(site):
    s = site({'pages/index.yaml': {'content': [
        TEXT,
        {'include': 'missing', 'disabled': True},
        {'type': 'section', 'disabled': True, 'content': [{'include': 'missing'}]},
    ]}})
    page, _ = s.page('')
    assert [w['type'] for w in page['content']] == ['richtext']


def test_an_include_brings_its_particle_with_the_override(site):
    s = site({'particles/cta.yaml': {'type': 'section', 'tone': 'primary', 'content': [TEXT]},
              'particles/pair.yaml': [TEXT, TEXT],
              'pages/index.yaml': {'content': [{'include': 'cta', 'with': {'tone': 'accent'}},
                                               {'include': 'pair'}]}})
    content = s.page('')[0]['content']
    assert content[0]['type'] == 'section' and content[0]['tone'] == 'accent'
    assert [w['type'] for w in content[1:]] == ['richtext', 'richtext']


def test_an_include_cycle_is_named(site):
    s = site({'particles/a.yaml': {'include': 'b'}, 'particles/b.yaml': {'include': 'a'},
              'pages/index.yaml': {'content': [{'include': 'a'}]}})
    with pytest.raises(SiteError, match='a -> b -> a'):
        s.page('')


@pytest.mark.parametrize('name', ['../site', 'a/../b', 'Index', 'a.b', '_base'])
def test_names_outside_the_pages_are_not_pages(site, name):
    s = site({'pages/index.yaml': {'content': [TEXT]}, 'site.yaml': {'title': 'x'}})
    with pytest.raises(PageNotFound):
        s.page(name)


def test_a_folder_page_is_its_index(site):
    s = site({'pages/lab/index.yaml': {'title': 'Lab'}})
    assert s.page('lab')[0]['title'] == 'Lab'


# ── Phase 2 ──────────────────────────────────────────────────────────────────

def test_defaults_and_coercions(site):
    s = site({'pages/index.yaml': {'content': [{'type': 'hero', 'height': '300'},
                                               {'type': 'section'}]}})
    hero, section = s.page('')[0]['content']
    assert hero['height'] == 300 and hero['tone'] == 'brand' and hero['align'] == 'center'
    assert section['tone'] == 'none' and section['width'] == 'contained' and section['content'] == []


def test_an_unknown_variant_falls_back_with_a_warning(site):
    s = site({'pages/index.yaml': {'content': [{'type': 'section', 'tone': 'greenpower'}]}})
    page, warnings = s.page('')
    assert page['content'][0]['tone'] == 'none'
    assert any("'greenpower' is not one of" in w for w in warnings)


def test_an_unknown_key_is_a_warning(site):
    s = site({'pages/index.yaml': {'content': [{'type': 'richtext', 'text': 'x', 'colour': 'red'}]}})
    assert any("no property 'colour'" in w for w in s.page('')[1])


def test_errors_name_the_path(site):
    s = site({'pages/index.yaml': {'content': [
        {'type': 'section', 'content': [{'type': 'richtext'}, {'type': 'marquee'}]},
        {'type': 'hero', 'height': 'tall'}]}})
    with pytest.raises(SiteError) as e:
        s.page('')
    assert 'content.0.content.0.text: required' in str(e.value)
    assert "content.0.content.1: unknown widget 'marquee'" in str(e.value)
    assert "content.1.height: a number, not 'tall'" in str(e.value)


# ── The widgets ──────────────────────────────────────────────────────────────

def widget_folder(root: Path, files: dict) -> Path:
    write(root, files)
    return root


def test_a_second_widget_of_a_type_is_refused(tmp_path):
    other = widget_folder(tmp_path / 'other', {'richtext.yaml': {'properties': []},
                                               'richtext.html': '<p>other</p>'})
    with pytest.raises(SiteError, match="already defined by website"):
        load_widgets(WIDGETS + [('mine', other)])


def test_a_widget_that_replaces_takes_the_place(site, tmp_path):
    other = widget_folder(tmp_path / 'other', {
        'richtext.yaml': {'replaces': True, 'properties': [{'name': 'text', 'type': 'markdown'}]},
        'richtext.html': '<p class="mine">{{ w.text }}</p>'})
    s = site({'pages/index.yaml': {'content': [TEXT]}}, widgets=WIDGETS + [('mine', other)])
    assert '<p class="mine">Hello</p>' in s.render('')


def test_a_widget_needs_its_template_and_known_shared_properties(tmp_path):
    with pytest.raises(SiteError, match='template card.html is missing'):
        load_widgets([('x', widget_folder(tmp_path / 'a', {'card.yaml': {'properties': []}}))])
    with pytest.raises(SiteError, match="'use: shade'"):
        load_widgets([('x', widget_folder(tmp_path / 'b', {
            'card.yaml': {'properties': [{'use': 'shade'}]}, 'card.html': ''}))])


def test_a_shared_property_can_be_narrowed(tmp_path):
    folder = widget_folder(tmp_path / 'w', {
        '_properties.yaml': {'tone': {'type': 'select', 'default': 'a',
                                      'options': {'a': 'cls-a', 'b': 'cls-b', 'c': 'cls-c'}}},
        'card.yaml': {'properties': [{'use': 'tone', 'options': ['a', 'b']}]},
        'card.html': '{{ v.tone }}'})
    assert list(load_widgets([('x', folder)])['card'].props['tone'].options) == ['a', 'b']


# ── Phase 3 ──────────────────────────────────────────────────────────────────

def test_variants_reach_the_template_as_classes(site):
    s = site({'pages/index.yaml': {'content': [
        {'type': 'section', 'tone': 'muted', 'space': 'airy',
         'content': [{'type': 'richtext', 'text': 'x', 'prose': 'lead'}]}]}})
    html = s.render('')
    assert 'bg-surface-muted text-fg py-20' in html
    assert 'text-lg italic' in html


def test_links_hang_from_the_base(site):
    s = site({'site.yaml': {'title': 'T', 'nav': [{'label': 'About', 'href': '/about'}]},
              'pages/index.yaml': {'content': [
                  {'type': 'hero', 'cta': {'href': '/about'}},
                  {'type': 'richtext', 'text': '[a](/dusk) [b](https://example.org) [c](#top)'}]}})
    html = s.render('')
    assert html.count('href="/site/about"') == 2
    assert 'href="/site/dusk"' in html
    assert 'href="https://example.org"' in html and 'href="#top"' in html
    assert 'href="/site/_assets/site.css"' in html


def test_text_is_escaped(site):
    s = site({'pages/index.yaml': {'title': '<b>x</b>', 'content': [
        {'type': 'hero', 'title': '<script>alert(1)</script>'},
        {'type': 'richtext', 'text': '<script>alert(2)</script>'}]}})
    html = s.render('')
    assert '<script>' not in html and '<b>x</b>' not in html


# ── The catalog ──────────────────────────────────────────────────────────────

def test_every_example_renders_clean(site):
    s = site({})
    for spec in s.widgets.values():
        if not spec.example:
            continue
        validator = Validator(s.widgets, s.icons)
        validator.widget(spec.example, spec.type)
        assert not validator.errors and not validator.warnings, (spec.type, validator.errors,
                                                                 validator.warnings)
    entries = s.catalog()
    assert all(e['error'] is None for e in entries)
    assert {e['widget'].type for e in entries if e['preview']} >= {'card', 'bento', 'cite', 'accordion'}


def test_an_unknown_icon_is_refused_and_the_site_icon_wins(site):
    page = {'pages/index.yaml': {'content': [{'type': 'card', 'icon': 'nope'}]},
            'icons/bolt.svg': '<svg xmlns="http://www.w3.org/2000/svg" data-own="1"></svg>'}
    s = site(page)
    with pytest.raises(SiteError, match=r"content\.0\.icon: no icon 'nope'"):
        s.page('index')
    write(s.root, {'pages/index.yaml': {'content': [{'type': 'card', 'icon': 'bolt'}]}})
    assert 'data-own="1"' in s.render('index')


def test_cite_is_a_card_with_the_quote_defaults(site):
    s = site({'pages/index.yaml': {'content': [{'type': 'cite', 'text': 'Read <more>', 'author': 'Ann'}]}})
    html = s.render('index')
    assert '<blockquote>' in html and 'Read &lt;more&gt;' in html and 'Ann' in html
    assert 'bg-surface-muted' in html and 'shadow-floating' in html      # muted, floating
    assert '<path d="M10 6H5' in html                                     # the quote icon


def test_uid_is_unique_in_a_page_and_starts_again_on_the_next(site):
    acc = {'type': 'accordion', 'exclusive': True, 'items': [{'title': 'A'}, {'title': 'B'}]}
    s = site({'pages/index.yaml': {'content': [acc, acc]}})
    html = s.render('index')
    assert html.count('name="accordion-1"') == 2 and html.count('name="accordion-2"') == 2
    assert s.render('index') == html


def test_a_bento_cell_spans_at_most_the_columns(site):
    s = site({'pages/index.yaml': {'content': [
        {'type': 'bento', 'columns': 3, 'items': [{'span': 5, 'content': [TEXT]}]}]}})
    assert '--span: 3;' in s.render('index')


def test_a_page_loads_the_scripts_of_the_widgets_it_uses(site):
    tabs = {'type': 'tabs', 'items': [{'label': 'A', 'content': [
        {'type': 'video', 'video': 'abc'}]}]}
    s = site({'pages/index.yaml': {'content': [tabs]},
              'pages/plain.yaml': {'content': [TEXT]}})
    html = s.render('index')
    assert html.count('<script type="module"') == 2
    assert 'src="/site/_widgets/tabs.js"' in html and 'src="/site/_widgets/video.js"' in html
    assert '<script' not in s.render('plain')
    assert s.script('tabs').name == 'tabs.js' and s.script('card') is None


def test_a_video_id_stays_inside_its_url(site):
    s = site({'pages/index.yaml': {'content': [
        {'type': 'video', 'video': 'x?autoplay=0&list="a"'}]}})
    html = s.render('index')
    assert 'embed/x%3Fautoplay%3D0%26list%3D%22a%22?autoplay=1' in html
