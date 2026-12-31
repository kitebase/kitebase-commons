"""
The site as files: what the visitor sees, drawn once and written in a folder.

What has to hold: every page is there with the pages its links lead to, the one
of a record and the further ones of a list, and no address is left that only the
server answers; what depends on who is looking stays out; a page the visitor may
not see is said, and a link to what is not there too; a second export writes
nothing, and one after a change writes that page and removes what is gone; a
folder of someone else's is not touched, and a site with a mistake writes nothing;
what is read from outside, a feed and the picture of a page, holds whole addresses.

    (cd commons/demo && uv run pytest -q ../plugins/website/tests)
"""
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN.parent))

from kitebase.media import Media                                         # noqa: E402

from website import export                                               # noqa: E402
from website.engine import Site, SiteError, load_widgets                 # noqa: E402

WIDGETS = load_widgets([('website', PLUGIN / 'widgets')])
BOOKS = [{'id': i, 'title': f'Book {i}'} for i in range(1, 6)]


def shelf(**more):
    return {'type': 'list', 'endpoint': 'books', 'page_size': 2,
            'item': {'type': 'card', 'title': '{title}', 'href': '/books/{id}', 'image': '{cover}'}, **more}


PAGES = {
    'index': {'content': [shelf(), shelf(id='news'),
                          {'type': 'richtext', 'text': 'For strangers', 'access': '$anonymous'},
                          {'type': 'login'}]},
    'about': {'content': [{'type': 'richtext', 'text': '[home](/) [hours](/about#hours) [out](https://example.org/x)'}]},
    'mine': {'access': 'Loan.read', 'content': []},
    '_base': {'content': []},
    'books/[id]': {'record': {'endpoint': 'book', 'params': {'id': '{path.id}'}},
                   'title': '{record.title}', 'content': [{'type': 'card', 'title': '{record.title}'}]},
}


@pytest.fixture
def site(tmp_path, monkeypatch):
    """`make(pages)` writes them; `run()` exports into out/ and gives the report."""
    root, out = tmp_path / 'site', tmp_path / 'out'
    (tmp_path / 'pictures').mkdir()
    (tmp_path / 'pictures/My cover.png').write_bytes(b'a picture')
    media = Media({'roots': {'pictures': {'type': 'fs', 'path': str(tmp_path / 'pictures')}}})
    media.set_signing_key('a key for the test')
    rows = [dict(b) for b in BOOKS]

    def fetch(source, offset, limit):
        found = rows if source['endpoint'] == 'books' else \
            [r for r in rows if str(r['id']) == source['params']['id']]
        found = [{**r, 'cover': media.url('pictures:My cover.png')} for r in found]
        return found[offset:offset + limit if limit else None], len(found)

    def build(app, base, api, static, address):
        return Site(root, WIDGETS, [PLUGIN / 'templates'], base, [PLUGIN / 'icons'], fetch, api=api,
                    allowed=lambda access: False, static=static, address=address)

    said = {'url': ''}
    monkeypatch.setattr(export, 'build_site', build)
    monkeypatch.setattr(export, 'options', lambda app: said)

    def make(pages, **config):
        for name, data in pages.items():
            path = root / 'pages' / f'{name}.yaml'
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(yaml.safe_dump(data), encoding='utf-8')
        (root / 'assets').mkdir(exist_ok=True)
        (root / 'assets/site.css').write_text('body {}', encoding='utf-8')
        (root / 'site.yaml').write_text(yaml.safe_dump(config), encoding='utf-8')

    app = SimpleNamespace(media=media)
    return SimpleNamespace(root=root, out=out, rows=rows, make=make, said=said, app=app,
                           run=lambda base=None: export.export_site(app, out, base))


def files(out):
    return {p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file()} - {export.MANIFEST}


def test_the_pages_and_what_their_links_lead_to(site):
    site.make(PAGES)
    report = site.run()
    found = files(site.out)
    assert {'index.html', 'page/2/index.html', 'page/3/index.html', 'news/2/index.html', 'news/3/index.html',
            'about/index.html', '_assets/site.css', 'robots.txt'} | {f'books/{i}/index.html' for i in range(1, 6)} \
        == {f for f in found if not f.startswith('_media/')}
    assert report.left_out == ['mine'] and not [w for w in report.warnings if 'links to' in w]
    # One picture, whatever the books that show it.
    assert len([f for f in found if f.startswith('_media/My-cover-')]) == 1


@pytest.mark.parametrize('base', ['', '/library'])
def test_every_address_is_a_file_of_the_folder(site, base):
    site.make(PAGES)
    site.run(base)
    for path in site.out.rglob('*.html'):
        for address in re.findall(r'(?:href|src)="([^"#]+)', path.read_text(encoding='utf-8')):
            if address.startswith('https://example.org'):
                continue
            if address.startswith('data:'):
                continue
            assert address.startswith(f'{base}/') and '?' not in address
            target = site.out / address[len(base) + 1:]
            assert (target / 'index.html' if address.endswith('/') else target).is_file(), address
    assert f'href="{base}/about/#hours"' in (site.out / 'about/index.html').read_text(encoding='utf-8')


def test_what_depends_on_who_is_looking_is_not_drawn(site):
    site.make(PAGES)
    site.run()
    home = (site.out / 'index.html').read_text(encoding='utf-8')
    assert 'Book 1' in home and 'For strangers' not in home and '<form' not in home


def test_a_link_to_what_is_not_there_is_said(site):
    site.make({**PAGES, 'about': {'content': [{'type': 'richtext', 'text': '[a](/mine) [b](/nowhere) [c](/login)'}]}})
    said = '\n'.join(site.run().warnings)
    assert all(f'about: links to /{name}, which is not in the export' in said for name in ('mine', 'nowhere', 'login'))


def test_only_what_changed_is_written_and_what_is_gone_is_removed(site):
    site.make(PAGES)
    site.run()
    again = site.run()
    assert again.written == [] and again.removed == []
    site.rows[0]['title'] = 'Another title'
    assert set(site.run().written) == {'index.html', 'books/1/index.html', *[f'news/{n}/index.html' for n in (2, 3)],
                                       *[f'page/{n}/index.html' for n in (2, 3)]}
    del site.rows[4]
    report = site.run()
    assert {'books/5/index.html', 'page/3/index.html', 'news/3/index.html'} == set(report.removed)
    assert not (site.out / 'books/5').exists() and (site.out / 'books/4').exists()


def test_a_folder_of_someone_else_is_not_touched(site):
    site.make(PAGES)
    site.out.mkdir()
    (site.out / 'mine.txt').write_text('keep me', encoding='utf-8')
    with pytest.raises(SiteError, match='not an export'):
        site.run()
    assert files(site.out) == {'mine.txt'}


def test_a_file_put_beside_the_export_stays(site):
    site.make(PAGES)
    site.run()
    (site.out / 'CNAME').write_text('example.org', encoding='utf-8')
    site.run()
    assert (site.out / 'CNAME').is_file()


def test_a_site_with_a_mistake_writes_nothing(site):
    site.make({**PAGES, 'wrong': {'content': [{'type': 'marquee'}]}})
    with pytest.raises(SiteError, match='marquee'):
        site.run()
    assert not site.out.exists()


@pytest.mark.parametrize('where, path', [
    ('', ''), ('/', ''), ('https://example.com', ''), ('https://example.com/', ''),
    ('shop', '/shop'), ('/shop/', '/shop'), ('https://example.com/shop/', '/shop'),
    ('/a/shop', '/a/shop')])
def test_the_base_is_a_path_or_a_whole_address(where, path):
    assert export.base_path(where) == path


@pytest.mark.parametrize('url, base, found', [
    ('', None, ('', '')), ('', '/shop', ('/shop', '')),
    ('https://example.com/shop', None, ('/shop', 'https://example.com/shop')),
    ('https://example.com/shop', '', ('', 'https://example.com')),
    ('https://example.com', '/new', ('/new', 'https://example.com/new')),
    ('https://example.com', 'http://localhost:8000/', ('', 'http://localhost:8000'))])
def test_where_it_is_published_is_what_the_config_says_unless_told(url, base, found):
    assert export.published(url, base) == found


NEWS = {'title': 'News', 'content': [shelf()], 'feed': {
    'from': {'endpoint': 'books'}, 'item': {'title': '{title}', 'href': '/books/{id}'}}}


def test_the_feed_is_a_file_beside_its_page_with_whole_addresses(site):
    site.make({**PAGES, 'news': NEWS})
    site.said['url'] = 'https://example.com/library'
    site.run()
    assert 'href="/library/news/feed.xml"' in (site.out / 'news/index.html').read_text(encoding='utf-8')
    text = (site.out / 'news/feed.xml').read_text(encoding='utf-8')
    assert '<link>https://example.com/library/books/1/</link>' in text
    assert site.run().written == []


def test_with_no_address_there_is_no_feed(site):
    site.make({**PAGES, 'news': NEWS})
    site.run()
    assert 'news/feed.xml' not in files(site.out)


def test_the_picture_of_a_page_is_a_file_with_a_whole_address(site):
    site.make({**PAGES, 'books/[id]': {**PAGES['books/[id]'], 'image': '{record.cover}'}})
    site.run('https://example.com/library')
    html = (site.out / 'books/1/index.html').read_text(encoding='utf-8')
    found = re.search(r'property="og:image" content="https://example.com/library/([^"]+)"', html)
    assert (site.out / found.group(1)).read_bytes() == b'a picture'


def test_the_sitemap_lists_the_pages_to_find_and_their_one_address(site):
    site.make({**PAGES, 'quiet': {'search': False, 'content': []}, 'about': {**PAGES['about'], 'title': 'About'}})
    site.run('https://example.com')
    found = re.findall('<loc>(.*?)</loc>', (site.out / 'sitemap.xml').read_text(encoding='utf-8'))
    assert found == ['https://example.com/', 'https://example.com/about/',
                     *(f'https://example.com/books/{n}/' for n in range(1, 6))]
    for address in found:
        path = address.removeprefix('https://example.com/')
        html = (site.out / path / 'index.html').read_text(encoding='utf-8')
        assert f'<link rel="canonical" href="{address}">' in html
    assert 'noindex' in (site.out / 'quiet/index.html').read_text(encoding='utf-8')
    second = (site.out / 'page/2/index.html').read_text(encoding='utf-8')
    assert 'canonical" href="https://example.com/page/2/"' in second
    assert 'Sitemap: https://example.com/sitemap.xml' in (site.out / 'robots.txt').read_text(encoding='utf-8')


def test_under_a_path_there_is_a_sitemap_and_no_robots(site):
    site.make(PAGES)
    site.run('https://example.com/library')
    assert 'sitemap.xml' in files(site.out) and 'robots.txt' not in files(site.out)


def test_the_export_says_what_makes_a_page_hard_to_find(site):
    site.make({'index': {'title': 'Home', 'description': 'All', 'content': [{'type': 'richtext', 'text': '# Home'}]},
               'a': {'title': 'Same', 'description': 'x', 'content': [{'type': 'richtext', 'text': '# A'}]},
               'b': {'title': 'Same', 'content': []}, 'c': {'search': False, 'content': []}}, title='Shop')
    said = [str(w) for w in site.run().warnings]
    assert any(w.startswith('no description') and w.endswith(': /b') for w in said)
    assert 'no main heading: /b' in said
    assert "the same title, 'Same - Shop': /a, /b" in said


def test_the_picture_of_the_facts_is_a_file_too(site):
    site.make({**PAGES, 'books/[id]': {**PAGES['books/[id]'], 'schema_org': {
        'type': 'Book', 'name': '{record.title}', 'image': '{record.cover}'}}})
    site.run('https://example.com/library')
    html = (site.out / 'books/1/index.html').read_text(encoding='utf-8')
    found = re.search(r'"image": "https://example.com/library/(_media/[^"]+)"', html)
    assert (site.out / found.group(1)).read_bytes() == b'a picture'


def test_the_advice_on_the_texts_is_counted_and_nothing_is_written_to_say_it(site):
    book = {**PAGES['books/[id]'], 'keyphrase': '{record.title} novel'}
    site.make({**PAGES, 'books/[id]': book, 'about': {**PAGES['about'], 'review': False},
               'hidden': {'search': False, 'content': []}})
    report = export.review_site(site.app)
    assert not site.out.exists()
    assert {a.page for a in report.advice if a.rule == 'keyphrase'} == {f'books/{i}' for i in range(1, 6)}
    assert any(a.text.startswith("'Book 3 novel' is not in the ") for a in report.advice)
    assert not any(a.page in ('about', 'hidden') for a in report.advice)
    said = str(site.run())
    assert f'{len(report.advice)} pieces of advice' in said and 'novel' not in said
