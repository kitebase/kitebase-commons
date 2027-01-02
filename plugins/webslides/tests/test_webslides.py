"""
Presentations as pages of the site.

What has to hold: a text is divided at its `---`, never inside a block of code; what follows
`Note:` and the `notes:` of a slide are in the page only for the frames of the panel, and only
where there is one, which speaks the language of the site; `Detail:` marks a further look;
a chapter is a particle spliced in its place, and a `disabled` slide is not there; the frame
has nothing of the site's; the margins a `deck` declares are on every slide but the covers and
the ones in `full`, and the chosen words are escaped; each example draws. The printing, where there is a browser, gives
a page to each slide, without the details when they are not wanted.

    (cd commons/demo && uv run pytest -q ../plugins/webslides/tests)
"""
import io
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

PLUGIN = Path(__file__).resolve().parents[1]
WEBSITE = PLUGIN.parent / 'website'
sys.path.insert(0, str(PLUGIN.parent))

from website import words                                                # noqa: E402
from website.engine import Site, SiteError, load_widgets                 # noqa: E402

from webslides import pdf, speaker                                       # noqa: E402
from webslides.deck import split, webslides_split                        # noqa: E402

WIDGETS = load_widgets([('website', WEBSITE / 'widgets'), ('webslides', PLUGIN / 'widgets')])


PANEL = {'on': False}


def ask(endpoint, params):
    return {'webslides_split': webslides_split, 'webslides_speaker': lambda _: PANEL['on'],
            'webslides_decks': lambda _: [{'title': 'A talk', 'href': '/talk'}] if PANEL['on'] else None}[endpoint](params)


@pytest.fixture
def panel(monkeypatch):
    monkeypatch.setitem(PANEL, 'on', True)


@pytest.fixture
def draw(tmp_path):
    def make(content, particles=None, params=None, static=False) -> str:
        files = {'pages/index': {'title': 'A talk', 'frame': 'slides', 'content': content},
                 **{f'particles/{name}': data for name, data in (particles or {}).items()}}
        for name, data in files.items():
            path = tmp_path / f'{name}.yaml'
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(yaml.safe_dump(data), encoding='utf-8')
        return Site(tmp_path, WIDGETS, [PLUGIN / 'templates', WEBSITE / 'templates'], '',
                    [WEBSITE / 'icons'], ask=ask, static=static).render('', params)
    return make


def test_a_text_is_divided_into_slides():
    assert [s['text'] for s in split('## One\n- a\n---\n\n## Two\n\n---\n\n---\n')] == ['## One\n- a', '## Two']


def test_a_note_ends_with_its_slide_wherever_it_is_written():
    first, second = split('- a point\nNote: say this\n\nand this\n\n---\n\nNext')
    assert first == {'text': '- a point', 'notes': 'say this\n\nand this', 'detail': False}
    assert second['notes'] == ''


def test_a_detail_is_said_at_the_top_only():
    first, second = split('\nDetail:\n## More\n\n---\n\n## On\nDetail:')
    assert (first['text'], first['detail']) == ('## More', True)
    assert (second['text'], second['detail']) == ('## On\nDetail:', False)


@pytest.mark.parametrize('fence', ['```', '~~~~'])
def test_in_a_block_of_code_nothing_divides(fence):
    text = f'{fence}yaml\n---\nNote: a key\n{fence}'
    assert split(text + '\nNote: mine') == [{'text': text, 'notes': 'mine', 'detail': False}]


NOTED = [{'type': 'slide', 'title': 'One', 'notes': 'SECRET'},
         {'type': 'slides', 'text': '- two\nNote: SECRET\n\n---\n\nthree'}]


def test_the_notes_are_not_in_the_page(draw):
    html = draw(NOTED)
    assert 'SECRET' not in html and html.count('<section class="slide') == 3
    assert 'SECRET' not in draw(NOTED, params={'speaker': '1'})


def test_the_frames_of_the_panel_have_the_notes(draw, panel):
    assert draw(NOTED, params={'speaker': '1'}).count('<template class="slide-notes"><p>SECRET') == 2
    assert 'SECRET' not in draw(NOTED)


def test_the_panel_is_only_where_it_is_said(draw, monkeypatch):
    content = {'type': 'slides-panel'}
    assert '<slides-panel' not in draw(content)
    monkeypatch.setitem(PANEL, 'on', True)
    assert '<slides-panel' in draw(content) and '<option value="/talk">A talk' in draw(content)
    assert '<slides-panel' not in draw(content, static=True)


@pytest.mark.parametrize('config, on', [({}, False), ({'webslides': None}, False), ({'webslides': {'panel': 'no'}}, False),
                                        ({'webslides': {'panel': True}}, True)])
def test_the_panel_is_off_unless_true(config, on):
    assert speaker.panel_on(SimpleNamespace(plugins=SimpleNamespace(config=config))) is on


def test_the_panel_offers_the_presentations(tmp_path):
    pages = {'b': {'title': 'Second', 'frame': 'slides'}, 'a/one': {'title': 'First', 'frame': 'slides'},
             'about': {'title': 'No slides'}, 'mine': {'frame': 'slides', 'access': 'Loan.read'}}
    for name, data in pages.items():
        path = tmp_path / 'pages' / f'{name}.yaml'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(data), encoding='utf-8')
    (tmp_path / 'pages/broken.yaml').write_text('title: [', encoding='utf-8')
    site = Site(tmp_path, WIDGETS, [WEBSITE / 'templates'], '/site', allowed=lambda access: False)
    assert speaker.decks(site) == [{'title': 'First', 'href': '/site/a/one'}, {'title': 'Second', 'href': '/site/b'}]


def test_a_chapter_is_a_particle_and_a_disabled_slide_is_not_there(draw):
    html = draw([{'include': 'one'}, {'type': 'slide', 'title': 'Last'}],
                {'one': [{'type': 'slides', 'text': '## A\n\n---\n\nDetail:\n## B'},
                         {'type': 'slide', 'title': 'Parked', 'disabled': True}]})
    assert html.index('<h2>A') < html.index('<h2>B') < html.index('Last')
    assert 'Parked' not in html and html.count('data-detail') == 1


def test_the_frame_has_the_slides_alone(draw):
    html = draw([{'type': 'slide', 'title': 'One'}])
    assert '<main class="slides">' in html and '_widgets/slide.js' in html
    assert '<header' not in html and '<footer' not in html


def test_the_deck_is_on_every_slide_but_covers_and_full(draw):
    slides = [{'type': 'slides', 'text': '# Cover\n\n---\n\n## One'}, {'type': 'slide', 'title': 'Two'},
              {'type': 'slide', 'full': True, 'items': [{'content': [{'type': 'richtext', 'text': 'All'}]}]}]
    html = draw([{'type': 'deck', 'header': 'Ink & paper', 'footer': 'Ada', 'title': True}, *slides])
    assert html.count('<section class="slide') == 4
    assert html.count('<span>Ink &amp; paper</span>') == html.count('>Ada</div>') == 2
    assert '<main class="slides slides-titled">' in html and '<!--deck-->' not in html
    assert 'slide-footer' not in draw(slides)


def test_the_format_is_of_the_screen_and_of_the_paper(draw):
    one = {'type': 'slide', 'title': 'One'}
    for content in ([one], [{'type': 'deck'}, one]):
        html = draw(content)
        assert '<main class="slides">' in html and 'size: 13.333in 7.5in' in html
    html = draw([{'type': 'deck', 'format': 'classic'}, one])
    assert '<main class="slides slides-classic">' in html and 'size: 13.333in 10in' in html


def test_a_cell_alone_has_the_whole_grid(draw):
    html = draw([{'type': 'slide', 'items': [{'content': [{'type': 'richtext', 'text': 'All'}]}]}])
    assert '--cols: 1;' in html


@pytest.mark.parametrize('kind', ['slide', 'slides'])
def test_the_examples_draw(draw, kind):
    assert '<section class="slide' in draw([WIDGETS[kind].example])


def test_a_slide_to_a_page(draw, tmp_path):
    pypdf = pytest.importorskip('pypdf')
    try:
        pdf.find_browser()
    except SiteError:
        pytest.skip('no browser to print with')
    html = draw([{'type': 'slides', 'text': '## One\n\n---\n\nDetail:\n## More\n\n---\n\n## Two'}])
    out = tmp_path / 'out'
    (out / '_widgets').mkdir(parents=True)
    (out / '_assets').mkdir()
    (out / 'index.html').write_text(html, encoding='utf-8')
    (out / '_widgets/slide.js').write_bytes((PLUGIN / 'widgets/slide.js').read_bytes())
    css = (PLUGIN / 'theme/base.css').read_text(encoding='utf-8').replace('@apply rounded-soft;', '')
    (out / '_assets/site.css').write_text('* { margin: 0; box-sizing: border-box; }\n' + css, encoding='utf-8')
    for details, pages in ((True, 3), (False, 2)):
        pdf.print_pdf(out, '', tmp_path / 'talk.pdf', details)
        assert len(pypdf.PdfReader(io.BytesIO((tmp_path / 'talk.pdf').read_bytes())).pages) == pages


def test_the_panel_speaks_the_language_of_the_site(draw, panel, tmp_path):
    (tmp_path / 'site.yaml').write_text('lang: it', encoding='utf-8')
    html = draw({'type': 'slides-panel'})
    assert 'Mostra sullo schermo' in html and 'Solo qui' in html and 'Show on' not in html


def test_every_word_of_the_panel_is_translated():
    source = (PLUGIN / 'widgets/slides-panel.html').read_text(encoding='utf-8')
    found = re.findall(r"_\('([^']+)'\)", source)
    assert found and [w for w in found if words.say(w, 'it') == w] == []
