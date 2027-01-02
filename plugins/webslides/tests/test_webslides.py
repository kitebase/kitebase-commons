"""
Presentations as pages of the site.

What has to hold: a text is divided at its `---`, never inside a block of code; what follows
`Note:` and the `notes:` of a slide are never in the page; `Detail:` marks a further look;
a chapter is a particle spliced in its place, and a `disabled` slide is not there; the frame
has nothing of the site's; the margins a `deck` declares are on every slide but the covers and
the ones in `full`, and the chosen words are escaped; each example draws. The printing, where there is a browser, gives
a page to each slide, without the details when they are not wanted.

    (cd commons/demo && uv run pytest -q ../plugins/webslides/tests)
"""
import io
import sys
from pathlib import Path

import pytest
import yaml

PLUGIN = Path(__file__).resolve().parents[1]
WEBSITE = PLUGIN.parent / 'website'
sys.path.insert(0, str(PLUGIN.parent))

from website.engine import Site, SiteError, load_widgets                 # noqa: E402

from webslides import pdf                                                # noqa: E402
from webslides.deck import split, webslides_split                        # noqa: E402

WIDGETS = load_widgets([('website', WEBSITE / 'widgets'), ('webslides', PLUGIN / 'widgets')])


def ask(endpoint, params):
    assert endpoint == 'webslides_split'
    return webslides_split(params)


@pytest.fixture
def draw(tmp_path):
    def make(content, particles=None) -> str:
        files = {'pages/index': {'title': 'A talk', 'frame': 'slides', 'content': content},
                 **{f'particles/{name}': data for name, data in (particles or {}).items()}}
        for name, data in files.items():
            path = tmp_path / f'{name}.yaml'
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(yaml.safe_dump(data), encoding='utf-8')
        return Site(tmp_path, WIDGETS, [PLUGIN / 'templates', WEBSITE / 'templates'], '',
                    [WEBSITE / 'icons'], ask=ask).render('')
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


def test_the_notes_are_never_in_the_page(draw):
    html = draw([{'type': 'slide', 'title': 'One', 'notes': 'SECRET'},
                 {'type': 'slides', 'text': '- two\nNote: SECRET\n\n---\n\nthree'}])
    assert 'SECRET' not in html and html.count('<section class="slide') == 3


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
