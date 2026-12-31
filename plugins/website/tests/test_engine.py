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
A list renders each row as its item, `{field}` filled from the row (a field
alone keeps its type), turns pages through the request, keeps the other
parameters, shows its empty text when the rows are refused; a missing field
is named with the fields there are. A list property read from a source fills
its item per row, any other the item with the first row (none: as if
unwritten), its images hang from the API, a widget the viewer does not
see reads nothing, and a broken one is named with its path. A widget whose
schema names an endpoint draws its answer, asked with its properties, and
says so when the site reads no data.

    (cd server && uv run pytest -q ../commons/plugins/website/tests)
"""
import json
import re
import sys
from pathlib import Path

import pytest
import yaml

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN.parent))

from website.engine import (LoginRequired, PageNotFound, Site, SiteError, Validator,  # noqa: E402
                            load_widgets)

WIDGETS = [('website', PLUGIN / 'widgets')]


def write(root: Path, files: dict) -> None:
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else yaml.safe_dump(data), encoding='utf-8')


@pytest.fixture
def site(tmp_path):
    def make(files: dict, widgets=None, base='/site', fetch=None, **more) -> Site:
        write(tmp_path, files)
        return Site(tmp_path, load_widgets(widgets or WIDGETS),
                    [tmp_path / 'templates', PLUGIN / 'templates'], base,
                    [tmp_path / 'icons', PLUGIN / 'icons'], fetch, {'website': PLUGIN / 'templates'},
                    '/kitebase', **more)
    return make


TEXT = {'type': 'richtext', 'text': 'Hello'}


# ── The frame ────────────────────────────────────────────────────────────────

ASIDE = {'type': 'richtext', 'text': 'Opening hours'}


def test_an_aside_is_drawn_beside_the_content(site):
    s = site({'pages/index.yaml': {'content': [TEXT], 'aside': [ASIDE]},
              'pages/plain.yaml': {'content': [TEXT]}})
    html = s.render('')
    assert '<aside' in html and html.index('Hello') < html.index('Opening hours')
    assert '<aside' not in s.render('plain')


def test_the_aside_of_the_site_is_on_every_page_that_does_not_drop_it(site):
    s = site({'site.yaml': {'aside': [ASIDE]},
              'pages/index.yaml': {'content': [TEXT]},
              'pages/wide.yaml': {'content': [TEXT], 'aside': []}})
    assert 'Opening hours' in s.render('')
    assert '<aside' not in s.render('wide')


def test_a_broken_aside_is_named_where_it_is(site):
    s = site({'pages/index.yaml': {'aside': [{'type': 'marquee'}]}})
    with pytest.raises(SiteError, match=r'aside\.0: unknown widget'):
        s.render('')
    s = site({'site.yaml': {'aside': [{'type': 'marquee'}]}, 'pages/index.yaml': {}})
    with pytest.raises(SiteError, match=r'site\.yaml:\s+aside\.0'):
        s.render('')


def test_a_frame_extends_the_page_and_rewrites_its_blocks(site):
    s = site({'templates/_page_landing.html':
              '{% extends "_page.html" %}{% block header %}<p>No menu</p>{% endblock %}',
              'pages/index.yaml': {'frame': 'landing', 'content': [TEXT]},
              'pages/plain.yaml': {'content': [TEXT]}})
    html = s.render('')
    assert 'No menu' in html and '<header' not in html and 'Hello' in html
    assert '<header' in s.render('plain')


def test_a_frame_without_its_template_is_an_error(site):
    s = site({'pages/index.yaml': {'frame': 'landing'}})
    with pytest.raises(SiteError, match='_page_landing.html'):
        s.render('')
    s = site({'pages/index.yaml': {'frame': '../_page'}})
    with pytest.raises(SiteError, match='frame:'):
        s.render('')


def test_a_site_that_replaces_the_frame_can_extend_the_one_it_replaces(site):
    s = site({'templates/_page.html':
              '{% extends "website/_page.html" %}'
              '{% block head %}{{ super() }}<link rel="icon" href="/fav.ico">{% endblock %}',
              'pages/index.yaml': {'content': [TEXT]}})
    html = s.render('')
    assert 'rel="icon"' in html and '<header' in html and 'Hello' in html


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


def test_an_icon_of_another_set_goes_by_its_prefix(site):
    s = site({'pages/index.yaml': {'content': []},
              'icons/mine.json': json.dumps({'prefix': 'mine', 'icons': {
                  'kite': {'body': '<path d="M1 1"/>', 'width': 20}, 'gone': {'body': '<g/>', 'hidden': True}},
                  'aliases': {'glider': {'parent': 'kite'}}}),
              'icons/half.json': '404: Not Found'})
    assert s.icons.svg('mine:glider') == s.icons.svg('mine:kite')
    assert 'viewBox="0 0 20 16"' in s.icons.svg('mine:kite')
    assert 'kite' not in s.icons and 'half:kite' not in s.icons and 'truck' in s.icons
    assert s.icons.search('mine') == ['mine:kite']


def test_an_icon_written_wrong_says_which_look_like_it(site):
    s = site({'pages/index.yaml': {'content': [{'type': 'card', 'icon': 'trukc'}]}})
    with pytest.raises(SiteError, match=r"no icon 'trukc' \(is it truck"):
        s.page('index')


def test_cite_is_a_card_with_the_quote_defaults(site):
    s = site({'pages/index.yaml': {'content': [{'type': 'cite', 'text': 'Read <more>', 'author': 'Ann'}]}})
    html = s.render('index')
    assert '<blockquote>' in html and 'Read &lt;more&gt;' in html and 'Ann' in html
    assert 'bg-surface-muted' in html and 'shadow-floating' in html      # muted, floating
    assert str(s.icon('quote', 'h-16 w-16 opacity-90')) in html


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


# ── The list ─────────────────────────────────────────────────────────────────

BOOKS = [{'id': i, 'title': f'Book {i}', 'pages': 100 + i, 'note': None} for i in range(1, 8)]


def books(query, offset, limit):
    rows = BOOKS[offset:offset + limit] if limit else BOOKS
    return [dict(r) for r in rows], len(BOOKS)


def a_list(**extra):
    return {'type': 'list', 'query': {'table': 'Book'},
            'item': {'type': 'card', 'title': '{title}', 'text': '{pages} pages{note}',
                     'href': '/books/{id}'}, **extra}


def test_a_list_renders_each_row_as_its_item(site):
    s = site({'pages/index.yaml': {'content': [a_list()]}}, fetch=books)
    html = s.render('index')
    assert html.count('<article') == 7
    assert 'Book 3' in html and '103 pages' in html and 'href="/site/books/3"' in html
    assert 'None' not in html


def test_a_field_alone_keeps_its_type(site):
    rows = lambda q, o, l: ([{'cols': 2}], 1)                       # noqa: E731
    s = site({'pages/index.yaml': {'content': [{
        'type': 'list', 'query': {'table': 'X'},
        'item': {'type': 'bento', 'columns': '{cols}', 'items': []}}]}}, fetch=rows)
    assert '--cols: 2;' in s.render('index')


def test_a_list_turns_its_pages_through_the_request(site):
    s = site({'pages/index.yaml': {'content': [a_list(page_size=3)]}}, fetch=books)
    first = s.render('index')
    assert 'Book 1' in first and 'Book 4' not in first and 'Page 1 of 3' in first
    assert 'href="/site/index?page=2"' in first and 'rel="prev"' not in first
    second = s.render('index', {'page': '2', 'lang': 'it'})
    assert 'Book 4' in second and 'Book 1' not in second
    assert 'href="/site/index?lang=it"' in second                # page 1 drops its number
    assert 'href="/site/index?lang=it&amp;page=3"' in second
    assert 'Book 1' in s.render('index', {'page': 'nope'})
    past = s.render('index', {'page': '99'})                     # past the end: the last page
    assert 'Book 7' in past and 'Page 3 of 3' in past and 'href="/site/index?page=2"' in past


def test_two_lists_turn_their_pages_apart(site):
    s = site({'pages/index.yaml': {'content': [a_list(id='a', page_size=3),
                                               a_list(id='b', page_size=3)]}}, fetch=books)
    html = s.render('index', {'a': '2'})
    assert html.count('Page 2 of 3') == 1 and html.count('Page 1 of 3') == 1
    assert 'href="/site/index?a=2&amp;b=2#b"' in html               # back to the list


def test_refused_rows_show_the_empty_text(site):
    s = site({'pages/index.yaml': {'content': [a_list(empty='Nothing here.')]}},
             fetch=lambda q, o, l: None)
    assert 'Nothing here.' in s.render('index')


def test_row_values_are_escaped_and_missing_fields_named(site):
    rows = lambda q, o, l: ([{'title': '<script>x</script>', 'pages': 1, 'id': 1, 'note': ''}], 1)  # noqa: E731
    s = site({'pages/index.yaml': {'content': [a_list()]}}, fetch=rows)
    assert '&lt;script&gt;' in s.render('index') and '<script>x' not in s.render('index')
    s = site({'pages/index.yaml': {'content': [a_list(item={'type': 'card', 'title': '{name}'})]}},
             fetch=rows)
    with pytest.raises(SiteError, match=r"no field 'name' in the row \(fields: id, note, pages, title\)"):
        s.render('index')


def test_a_site_without_data_says_so(site):
    s = site({'pages/index.yaml': {'content': [a_list()]}})
    with pytest.raises(SiteError, match='reads no data'):
        s.render('index')


def test_viewer_comes_from_the_schema(site, tmp_path):
    widgets = tmp_path / 'more'
    widgets.mkdir()
    (widgets / 'greeting.yaml').write_text('name: Greeting\nviewer: true\nproperties: []\n', encoding='utf-8')
    (widgets / 'greeting.html').write_text('<p>Hello, you</p>', encoding='utf-8')
    s = site({}, widgets=WIDGETS + [('bench', widgets)])
    assert s.widgets['greeting'].viewer and not s.widgets['list'].viewer


def test_an_image_from_the_data_hangs_from_the_api(site):
    def card(image):
        return {'type': 'card', 'title': 'T', 'image': image}
    s = site({'pages/index.yaml': {'content': [
        card('media/books/covers/1.jpg?v=medium&e=1&s=x'), card('_assets/hall.jpg'),
        card('https://example.com/a.jpg')]}})
    html = s.render('')
    assert 'src="/kitebase/media/books/covers/1.jpg?v=medium&amp;e=1&amp;s=x"' in html
    assert 'src="/site/_assets/hall.jpg"' in html and 'src="https://example.com/a.jpg"' in html


# ── Access ───────────────────────────────────────────────────────────────────

def watched(holds, login=True, who=None):
    """Site arguments for a viewer who holds `holds`, logged in as `who`."""
    return {'allowed': lambda access: access in holds, 'viewer': lambda: who, 'login': login}


def test_a_widget_shows_to_whoever_holds_its_access(site):
    page = {'content': [{'type': 'richtext', 'text': 'For all'},
                        {'type': 'richtext', 'text': 'For members', 'access': '$user'},
                        {'type': 'richtext', 'text': 'For strangers', 'access': '$anonymous'}]}
    html = site({'pages/index.yaml': page}).render('')
    assert 'For all' in html and 'For strangers' in html and 'For members' not in html
    html = site({'pages/index.yaml': page}, **watched({'$user'}, who={'username': 'm:anna'})).render('')
    assert 'For members' in html and 'For strangers' not in html


def test_a_page_refused_asks_the_stranger_to_log_in_and_hides_from_the_member(site):
    files = {'pages/mine.yaml': {'access': 'Loan.read', 'content': [TEXT]}}
    with pytest.raises(LoginRequired):
        site(files, **watched(set())).render('mine')
    with pytest.raises(PageNotFound):
        site(files, **watched(set(), who={'username': 'm:anna'})).render('mine')
    with pytest.raises(PageNotFound):                               # a site without login
        site(files, **watched(set(), login=False)).render('mine')
    assert 'Hello' in site(files, **watched({'Loan.read'}, who={'username': 'm:anna'})).render('mine')


def test_the_menu_shows_what_the_viewer_may_open(site):
    files = {'site.yaml': {'nav': [{'label': 'Home', 'href': '/'},
                                   {'label': 'Mine', 'href': '/mine', 'access': 'Loan.read'}]},
             'pages/index.yaml': {'content': [TEXT]}}
    stranger = site(files, **watched(set())).render('')
    assert 'Mine' not in stranger and 'Log in' in stranger
    member = site(files, **watched({'Loan.read'}, who={'username': 'm:anna', 'name': 'Anna'})).render('')
    assert 'Mine' in member and 'Anna' in member and 'Log out' in member


def test_a_plugin_brings_the_login_page(site):
    s = site({}, **watched(set()))
    s.loader.more = [PLUGIN / 'pages']
    html = s.render('login', {'next': '/site/mine', 'error': '1'})
    assert 'action="/site/_login"' in html and 'value="/site/mine"' in html
    assert 'role="alert"' in html


# ── Sources and the page of a record ─────────────────────────────────────────

BOOK_PAGE = {
    'title': '{record.title}',
    'record': {'query': {'table': 'Book', 'filters': {'conditions': [{'id': '{path.id}'}]}},
               'variants': {'cover': 'medium'}},
    'content': [{'type': 'richtext', 'text': '# {record.title}\n\n{record.pages} pages'}]}


def one_book(asked):
    """A fetch that records what it was asked and answers with book 7, or nothing."""
    def fetch(source, offset, limit):
        asked.append(source)
        wanted = source.get('query', {}).get('filters', {}).get('conditions', [{}])[0].get('id')
        return ([dict(BOOKS[6])], 1) if wanted in (None, '7') else ([], 0)
    return fetch


def test_a_parameter_page_shows_the_record_of_its_name(site):
    asked = []
    s = site({'pages/books/[id].yaml': BOOK_PAGE}, fetch=one_book(asked))
    html = s.render('books/7')
    assert '<title>Book 7</title>' in html and '107 pages' in html
    assert asked[0] == {'query': {'table': 'Book', 'filters': {'conditions': [{'id': '7'}]}},
                        'variants': {'cover': 'medium'}}


def test_no_record_is_no_page(site):
    s = site({'pages/books/[id].yaml': BOOK_PAGE}, fetch=one_book([]))
    with pytest.raises(PageNotFound):
        s.render('books/8')
    s = site({'pages/books/[id].yaml': BOOK_PAGE}, fetch=lambda q, o, l: None)
    with pytest.raises(PageNotFound):
        s.render('books/7')


def test_a_page_of_its_own_wins_over_the_parameter(site):
    s = site({'pages/books/[id].yaml': BOOK_PAGE,
              'pages/books/new.yaml': {'content': [TEXT]}}, fetch=one_book([]))
    assert 'Hello' in s.render('books/new')
    s = site({'pages/books/[id].yaml': BOOK_PAGE, 'pages/books/[slug].yaml': BOOK_PAGE})
    with pytest.raises(SiteError, match='one \\[parameter\\] page per folder'):
        s.render('books/7')


def test_a_list_in_a_record_page_keeps_its_own_fields(site):
    asked = []
    page = dict(BOOK_PAGE, content=[{
        'type': 'list', 'endpoint': 'book_reviews', 'params': {'book': '{path.id}'},
        'item': {'type': 'card', 'title': '{record.title}: {title}'}}])
    s = site({'pages/books/[id].yaml': page}, fetch=one_book(asked))
    assert 'Book 7: Book 7' in s.render('books/7')
    assert asked[1] == {'endpoint': 'book_reviews', 'params': {'book': '7'}}


def test_a_source_is_a_query_or_an_endpoint(site):
    both = {'type': 'list', 'query': {'table': 'Book'}, 'endpoint': 'x', 'item': TEXT}
    neither = {'type': 'list', 'item': TEXT}
    for widget in (both, neither):
        s = site({'pages/index.yaml': {'content': [widget]}}, fetch=books)
        with pytest.raises(SiteError, match='either query: .* or endpoint:'):
            s.render('index')


# ── A list property from a source ────────────────────────────────────────────

PHOTOS = [{'title': f'Photo {i}', 'url': f'media/dms/site/{i}.png?e=1&s=x',
           'thumb': f'media/dms/site/{i}.png?v=thumb&e=1&s=x'} for i in range(1, 5)]


def photos(asked):
    def fetch(source, offset, limit):
        asked.append((source, offset, limit))
        rows = PHOTOS[offset:offset + limit] if limit else PHOTOS
        return [dict(r) for r in rows], len(PHOTOS)
    return fetch


def a_gallery(**extra):
    return {'type': 'gallery', 'images': {
        'from': {'endpoint': 'dms_documents', 'params': {'tag': 'Site/Gallery'}},
        'item': {'src': '{url}', 'thumb': '{thumb}', 'alt': '{title}'}, **extra}}


def test_a_gallery_crops_its_thumbnails_unless_told_to_show_them_whole(site):
    images = [{'src': '/a.png'}]
    drawn = lambda **extra: re.search(r'<img src="[^"]*a\.png".*?>', site({'pages/index.yaml': {
        'content': [{'type': 'gallery', 'images': images, **extra}]}}).render(''), re.S).group()
    assert 'object-cover' in drawn()
    assert 'object-contain' in drawn(fit='contain') and 'object-cover' not in drawn(fit='contain')


def test_a_gallery_shows_the_images_of_its_source(site):
    asked = []
    html = site({'pages/index.yaml': {'content': [a_gallery(limit=3)]}},
                fetch=photos(asked)).render('')
    assert asked == [({'endpoint': 'dms_documents', 'params': {'tag': 'Site/Gallery'}}, 0, 3)]
    assert html.count('<li>') == 3 and 'alt="Photo 3"' in html and 'Photo 4' not in html
    assert 'href="/kitebase/media/dms/site/1.png?e=1&amp;s=x"' in html
    assert 'src="/kitebase/media/dms/site/1.png?v=thumb&amp;e=1&amp;s=x"' in html


def test_a_source_list_reads_nothing_for_a_widget_the_viewer_does_not_see(site):
    asked = []
    page = {'content': [dict(a_gallery(), access='$user')]}
    html = site({'pages/index.yaml': page}, fetch=photos(asked)).render('')
    assert asked == [] and '<site-gallery' not in html
    site({'pages/index.yaml': page}, fetch=photos(asked),
         **watched({'$user'}, who={'username': 'm:anna'})).render('')
    assert len(asked) == 1


def test_a_source_list_is_named_where_it_breaks(site):
    def broken(widget, message, fetch=photos([])):
        with pytest.raises(SiteError, match=message):
            site({'pages/index.yaml': {'content': [widget]}}, fetch=fetch).render('')
    broken(a_gallery(item='{url}'), r'content\.0\.images\.item: the mapping each row fills')
    broken(a_gallery(limit='all'), r'content\.0\.images\.limit: a number of rows')
    broken({'type': 'gallery', 'images': {'from': {}, 'item': {}}},
           r'content\.0\.images\.from: a source says either')
    broken(a_gallery(item={'src': '{link}'}), r"images\.item \(row 1\): no field 'link'")
    broken(a_gallery(), 'reads no data', fetch=None)


def test_a_single_value_is_the_item_of_the_first_row(site):
    asked = []
    card = {'type': 'card', 'title': 'Find us', 'image': {
        'from': {'endpoint': 'dms_documents', 'params': {'tag': 'entrance'}}, 'item': '{thumb}'}}
    html = site({'pages/index.yaml': {'content': [card]}}, fetch=photos(asked)).render('')
    assert asked[0][2] == 1
    assert 'src="/kitebase/media/dms/site/1.png?v=thumb&amp;e=1&amp;s=x"' in html
    nothing = lambda q, o, l: ([], 0)                               # noqa: E731
    html = site({'pages/index.yaml': {'content': [card]}}, fetch=nothing).render('')
    assert 'Find us' in html and '<img' not in html
    with pytest.raises(SiteError, match=r'content\.0\.image\.item: what the first row fills'):
        site({'pages/index.yaml': {'content': [dict(card, image={'from': card['image']['from']})]}},
             fetch=photos([])).render('')


# ── A widget with an endpoint ────────────────────────────────────────────────

def counter_widgets(tmp_path, endpoint='bench_count'):
    folder = tmp_path / 'more'
    folder.mkdir(exist_ok=True)
    (folder / 'counter.yaml').write_text(yaml.safe_dump({
        'name': 'Counter', 'endpoint': endpoint, 'properties': [
            {'name': 'what', 'type': 'select', 'options': ['loans', 'books']},
            {'name': 'label', 'type': 'text', 'default': 'right now'}]}), encoding='utf-8')
    (folder / 'counter.html').write_text(
        '{% if d %}<p>{{ d.count }} {{ w.what }} {{ w.label }}</p>{% else %}<p>No figures</p>{% endif %}',
        encoding='utf-8')
    return WIDGETS + [('bench', folder)]


def test_a_widget_draws_what_its_endpoint_answers_to_its_properties(site, tmp_path):
    asked = []

    def ask(endpoint, params):
        asked.append((endpoint, params))
        return {'count': 12} if params['what'] == 'loans' else None
    page = {'content': [{'type': 'counter', 'what': 'loans'},
                        {'type': 'counter', 'what': 'books', 'label': 'x'},
                        {'type': 'counter', 'what': 'loans', 'access': '$user'}]}
    html = site({'pages/index.yaml': page}, widgets=counter_widgets(tmp_path), ask=ask).render('')
    assert '<p>12 loans right now</p>' in html and '<p>No figures</p>' in html
    assert asked == [('bench_count', {'what': 'loans', 'label': 'right now'}),
                     ('bench_count', {'what': 'books', 'label': 'x'})]


def test_a_widget_with_an_endpoint_needs_a_site_that_reads(site, tmp_path):
    s = site({'pages/index.yaml': {'content': [{'type': 'counter'}]}}, widgets=counter_widgets(tmp_path))
    with pytest.raises(SiteError, match='counter: endpoint bench_count, but this site reads no data'):
        s.render('')
    with pytest.raises(SiteError, match='endpoint: is the name of the endpoint'):
        load_widgets(counter_widgets(tmp_path, endpoint=['x']))


def test_a_text_yaml_cannot_read_says_how_to_write_it(site):
    s = site({'pages/index.yaml': {'content': []}})
    (s.root / 'pages/index.yaml').write_text('content: [{type: card, title: Open today?, text: Yes}]\n', encoding='utf-8')
    with pytest.raises(SiteError, match='wants quotes'):
        s.render('')


def test_a_link_may_be_a_file_of_the_application(site):
    s = site({'pages/index.yaml': {'content': [{'type': 'card', 'title': 'a', 'href': 'media/dms/a.pdf?e=1&s=2'}]}})
    s.api = '/kitebase'
    assert 'href="/kitebase/media/dms/a.pdf?e=1&amp;s=2"' in s.render('')


@pytest.mark.parametrize('lang, text', [
    ('en', '16 December 2026'), ('it-IT', '16 dicembre 2026'), ('es', '16 de diciembre de 2026'),
    ('pl', '2026-12-16')])
def test_a_date_reads_in_the_language_of_the_page(lang, text):
    from website.engine import _fill
    row = {'day': '2026-12-16', 'none': None}
    assert _fill({'a': 'On {day|date}.', 'b': '{day|date}', 'c': '{none|date}', 'd': '{day}'},
                 row, 'x', lang=lang) == {'a': f'On {text}.', 'b': text, 'c': '', 'd': '2026-12-16'}


# ── Read from outside: the feed, the link shown by a social network ───────────

def a_feed(**item):
    return {'title': 'News', 'content': [], 'feed': {
        'from': {'query': {'table': 'Book'}}, 'limit': 2,
        'item': {'title': '{title} & more', 'href': '/books/{id}', 'date': '2026-12-16', **item}}}


def test_a_feed_holds_whole_addresses_and_the_dates_of_rss(site):
    from xml.etree import ElementTree as ET
    s = site({'site.yaml': {'title': 'Library'}, 'pages/news.yaml': a_feed()}, fetch=books,
             address='https://example.com/library/')
    assert 'type="application/rss+xml" title="News" href="/site/news/feed.xml"' in s.render('news')
    channel = ET.fromstring(s.feed('news').encode('utf-8')).find('channel')
    assert (channel.findtext('title'), channel.findtext('link')) == \
        ('News - Library', 'https://example.com/library/news')
    first, _ = channel.findall('item')
    assert [first.findtext(k) for k in ('title', 'link', 'guid', 'pubDate')] == \
        ['Book 1 & more', *['https://example.com/library/books/1'] * 2, 'Wed, 16 Dec 2026 00:00:00 +0000']


def test_a_feed_needs_an_address_and_a_page_that_has_one(site):
    s = site({'pages/news.yaml': a_feed(), 'pages/about.yaml': {'content': [TEXT]}}, fetch=books)
    assert 'rss+xml' not in s.render('news') and 'website: url:' in s.page('news')[1][0]
    with pytest.raises(SiteError, match='website: url:'):
        s.feed('news')
    with pytest.raises(PageNotFound):
        s.feed('about')


def test_a_feed_written_wrong_is_named(site):
    s = site({'pages/a.yaml': {'content': [], 'feed': {'endpoint': 'x'}},
              'pages/b.yaml': a_feed(summary='x')}, fetch=books, address='https://example.com')
    with pytest.raises(SiteError, match='feed: {from'):
        s.render('a')
    assert any('summary' in w for w in s.page('b')[1])


def test_a_page_says_its_title_and_its_picture_to_who_shows_a_link(site):
    s = site({'site.yaml': {'title': 'Library', 'image': '/_assets/front.jpg'},
              'pages/index.yaml': {'title': 'Home', 'description': 'Books', 'content': []},
              'pages/event.yaml': {'image': 'media/dms/a.jpg?e=1&s=2', 'content': []}})
    assert 'og:title" content="Home"' in s.render('') and 'og:image' not in s.render('')
    s.address = 'https://example.com/library'
    home, event = s.render(''), s.render('event')
    assert 'og:image" content="https://example.com/library/_assets/front.jpg"' in home
    assert 'og:url" content="https://example.com/library/"' in home
    assert 'og:image" content="https://example.com/kitebase/media/dms/a.jpg?e=1&amp;s=2"' in event
    assert 'og:title" content="Library"' in event


def test_a_list_with_no_row_and_no_empty_text_is_not_there(site):
    nothing = a_list(title='See also', empty='')
    s = site({'pages/index.yaml': {'content': [nothing]}}, fetch=lambda q, o, n: ([], 0))
    assert 'See also' not in s.render('')
    s = site({'pages/index.yaml': {'content': [{**nothing, 'flow': 'inline'}]}}, fetch=books)
    assert 'See also' in s.render('') and 'flex-wrap' in s.render('')


def test_an_image_alone_in_its_paragraph_is_a_figure(site):
    text = ('![A desk](media/dms/a.jpg?e=1&s=2 "Ours, <old>")\n\n![B](/_assets/b.jpg)\n\n'
            'Beside ![C](https://example.org/c.jpg "t") words')
    html = site({'pages/index.yaml': {'content': [{'type': 'richtext', 'text': text}]}}).render('')
    assert ('<figure><img src="/kitebase/media/dms/a.jpg?e=1&amp;s=2" alt="A desk" loading="lazy" />'
            '<figcaption>Ours, &lt;old&gt;</figcaption></figure>') in html
    assert '<figure><img src="/site/_assets/b.jpg" alt="B" loading="lazy" /></figure>' in html
    assert '<p>Beside <img src="https://example.org/c.jpg" alt="C" title="t" loading="lazy" /> words</p>' in html


def test_the_icon_of_the_tab_is_the_one_of_the_site_or_of_kitebase(site):
    page = {'pages/index.yaml': {'content': []}}
    assert '<link rel="icon" href="data:image/svg+xml;base64,' in site(page).render('')
    s = site({**page, 'site.yaml': {'icon': '/_assets/mine.png'}})
    assert '<link rel="icon" href="/site/_assets/mine.png">' in s.render('')


# ── The words of the site ─────────────────────────────────────────────────────

def test_the_words_of_the_site_follow_the_language_of_the_page(site):
    files = {'site.yaml': {'lang': 'it', 'words': {'Next': 'Avanti'}},
             'pages/index.yaml': {'content': [a_list(page_size=3), {'type': 'card', 'title': 'x', 'href': '/y', 'link': 'Next'}]},
             'pages/en.yaml': {'lang': 'en', 'content': [a_list(page_size=3)]},
             'pages/pl.yaml': {'lang': 'pl', 'content': [a_list(page_size=3)]}}
    s = site(files, fetch=books)
    page = s.render('')
    assert 'Pagina 1 di 3' in page and 'Scopri di più' in page and 'aria-label="Pagine"' in page
    assert 'Avanti &rarr;' in page                  # the site's own word
    assert '>Next &rarr;' in page                   # what a page writes stays as it is written
    assert 'Page 1 of 3' in s.render('en') and 'Page 1 of 3' in s.render('pl')


def test_every_word_the_templates_say_is_in_the_languages_we_have():
    import re
    from website.forms import MESSAGES
    from website.words import _WORDS, LANGS
    said = set(MESSAGES.values())
    for path in [*(PLUGIN / 'widgets').glob('*.html'), *(PLUGIN / 'templates').glob('*.html')]:
        said.update(re.findall(r"""_\('([^']+)'\)""", path.read_text(encoding='utf-8')))
    assert said <= set(_WORDS) and all(len(v) == len(LANGS) for v in _WORDS.values())


# ── The search engines ────────────────────────────────────────────────────────

def test_the_title_holds_the_site_once_and_not_at_home(site):
    s = site({'site.yaml': {'title': 'Library'}, 'pages/index.yaml': {'title': 'Books for all', 'content': []},
              'pages/news.yaml': {'title': 'News', 'content': []},
              'pages/about.yaml': {'title': 'About the Library', 'content': []}})
    titles = [s.render(name).split('<title>')[1].split('</title>')[0] for name in ('', 'news', 'about')]
    assert titles == ['Books for all', 'News - Library', 'About the Library']


def test_a_page_has_one_address_whatever_the_request_says(site):
    s = site({'pages/index.yaml': {'content': [a_list(page_size=3)]},
              'pages/mine.yaml': {'access': 'Loan.read', 'content': []}},
             fetch=books, address='https://example.com/site', allowed=lambda access: True)
    for params, at in (({}, ''), ({'utm_source': 'x', 'page': '1'}, ''), ({'page': '2', 'x': '1'}, '?page=2')):
        assert f'rel="canonical" href="https://example.com/site/{at}"' in s.render('', params)
        assert f'rel="canonical" href="https://example.com/site/{at}"' in s.render('index', params)
    mine = s.render('mine')
    assert 'content="noindex"' in mine and 'canonical' not in mine


def test_the_visit_finds_the_records_and_leaves_out_what_is_not_to_find(site):
    from website.search import visit
    s = site({'pages/index.yaml': {'content': [a_list(page_size=3), {
                  'type': 'richtext', 'text': '[file](/_assets/a.pdf) [out](https://example.org/x) [gone](/gone)'}]},
              'pages/books/[id].yaml': {'content': []}, 'pages/broken.yaml': {'content': [{'type': 'marquee'}]},
              'pages/quiet.yaml': {'search': False, 'content': []},
              'pages/mine.yaml': {'access': 'Loan.read', 'content': []}}, fetch=books, allowed=lambda access: False)
    assert sorted(visit(s)) == ['', *(f'books/{n}' for n in range(1, 8))]


def test_the_facts_of_a_page_are_what_it_declares(site):
    import json
    page = {'schema_org': {'type': 'Article', 'headline': 'A </script> in it', 'image': '/_assets/a.jpg', 'about': None,
                           'thumbnailUrl': ['/_assets/t.jpg'],
                           'author': {'type': 'Person', 'name': None}, 'keywords': ['ink', '']}, 'content': []}
    s = site({'site.yaml': {'schema_org': {'type': 'Store', 'name': 'Shop'}}, 'pages/index.yaml': {'content': []},
              'pages/post.yaml': page, 'pages/bad.yaml': {'schema_org': {'name': 'x'}, 'content': []}},
             address='https://example.com')

    def facts(name):
        return json.loads(s.render(name).split('ld+json">')[1].split('</script>')[0])
    assert facts('') == {'@context': 'https://schema.org', '@type': 'Store', 'name': 'Shop'}
    assert facts('post') == {'@context': 'https://schema.org', '@type': 'Article', 'headline': 'A </script> in it',
                             'image': 'https://example.com/_assets/a.jpg', 'keywords': ['ink'],
                             'thumbnailUrl': ['https://example.com/_assets/t.jpg']}
    with pytest.raises(SiteError, match='schema_org'):
        s.render('bad')


def test_the_home_says_the_site_is_a_website_by_its_title(site):
    import json
    s = site({'site.yaml': {'title': 'Ink', 'langs': {'it': {}}, 'schema_org': {'type': 'Store', 'name': 'Shop'}},
              'pages/index.yaml': {'content': []}, 'pages/it/index.yaml': {'content': []},
              'pages/post.yaml': {'content': []}}, address='https://example.com')

    def facts(name):
        html = s.render(name)
        return json.loads(html.split('ld+json">')[1].split('</script>')[0]) if 'ld+json' in html else None
    website = {'@context': 'https://schema.org', '@type': 'WebSite', 'name': 'Ink', 'url': 'https://example.com/'}
    assert facts('') == [{'@context': 'https://schema.org', '@type': 'Store', 'name': 'Shop'},
                         {**website, 'inLanguage': 'en'}]
    assert facts('it')[1] == {**website, 'inLanguage': 'it'}
    assert facts('post') is None
    s = site({'site.yaml': {'title': 'Ink', 'schema_org': {'type': 'WebSite', 'name': 'Ink books'}},
              'pages/index.yaml': {'content': []}})
    assert facts('') == {'@context': 'https://schema.org', '@type': 'WebSite', 'name': 'Ink books'}
