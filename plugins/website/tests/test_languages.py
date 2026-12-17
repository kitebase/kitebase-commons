"""
A site in more than one language (`langs:` in site.yaml).

What has to hold: the main language is at the root and each other one in the folder of its
code, whose pages read what `langs:` says over site.yaml; the header leads to the same page
in the other language, or to the nearest one above it; the search engines are told only of
pages that are the same; a form says what is wrong in the language of its page; a site that
names no language more is as it was.

    (cd commons/demo && uv run pytest -q ../plugins/website/tests)
"""
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN.parent))

import kitebase.web                                        # noqa: E402
from kitebase.media import Media                           # noqa: E402
from kitebase.web import WebRequest                        # noqa: E402

from website import export, routes                         # noqa: E402
from website.engine import SiteError                       # noqa: E402

HOME = 'https://bakery.example.org'
SITE = {'title': 'Bakery', 'footer': 'Open every day', 'lang': 'en',
        'nav': [{'label': 'Our bread', 'href': '/bread'}],
        'schema_org': {'type': 'Bakery', 'name': 'Bakery'},
        'langs': {'it': {'title': 'Forno', 'nav': [{'label': 'Il pane', 'href': '/it/bread'}]}}}


def page(title, *more):
    return {'title': title, 'content': [{'type': 'richtext', 'text': f'# {title}'}, *more]}


@pytest.fixture
def app(tmp_path, monkeypatch):
    def write(path, data):
        path = tmp_path / 'site' / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(data), encoding='utf-8')

    form = {'type': 'form', 'form': 'order'}
    write('site.yaml', SITE)
    write('pages/index.yaml', page('Welcome'))
    write('pages/bread.yaml', page('Bread', form))
    write('pages/news/index.yaml', page('News'))
    write('pages/news/oven.yaml', page('A new oven'))
    write('pages/it/index.yaml', page('Benvenuti'))
    write('pages/it/bread.yaml', page('Pane', form))
    write('pages/it/news/index.yaml', page('Notizie'))
    write('pages/it/storia.yaml', page('La storia'))
    write('forms/order.yaml', {'fields': [{'name': 'name', 'label': 'Name', 'required': True}],
                               'mail': {'account': 'office', 'to': 'info@example.org', 'subject': 'Order'}})
    media = Media({})
    media.set_signing_key('a key for the test')
    kitebase.web.set_secret('a-secret-for-the-sites-long-enough')
    monkeypatch.setattr(routes, '_SITES', {})
    return SimpleNamespace(write=write, media=media, plugins=SimpleNamespace(
        config={'website': {'base': '', 'url': HOME, 'forms': {'url': 'https://app.example.com'}}},
        resolve_path=lambda p: tmp_path / p, sorted=['website'],
        plugins={'website': SimpleNamespace(plugin_dir=PLUGIN)}))


def get(app, path, **query):
    return routes.handle(app, WebRequest(path, query=query, headers={'host': 'app.example.com'})).body


def switch(html):
    """Where the header leads, by language."""
    return {lang: href for href, lang in re.findall(r'<a href="([^"]*)" lang="[^"]*" hreflang="([^"]*)"', html)}


def alternates(html):
    return dict(re.findall(r'<link rel="alternate" hreflang="([^"]*)" href="([^"]*)"', html))


def test_a_folder_is_a_language_with_its_own_menu(app):
    english, italian = get(app, 'bread'), get(app, 'it/bread')
    assert '<html lang="en"' in english and 'Our bread' in english and 'Il pane' not in english
    assert '<html lang="it"' in italian and 'Il pane' in italian and 'Our bread' not in italian
    assert '<title>Pane - Forno</title>' in italian
    assert re.search(r'<a href="/it" class="role-heading[^"]*">Forno</a>', italian)
    assert 'Open every day' in italian              # what it does not say is the site's


def test_the_first_page_of_a_language_is_a_home(app):
    italian = get(app, 'it')
    assert '<title>Benvenuti - Forno</title>' not in italian and '<title>Benvenuti</title>' in italian
    assert 'application/ld+json' in italian and 'application/ld+json' not in get(app, 'it/bread')


def test_the_header_leads_to_the_same_page_or_the_nearest_above(app):
    assert switch(get(app, 'bread')) == switch(get(app, 'it/bread')) == {'en': '/bread', 'it': '/it/bread'}
    assert switch(get(app, 'news/oven')) == {'en': '/news/oven', 'it': '/it/news'}
    assert switch(get(app, 'it/storia')) == {'en': '/', 'it': '/it/storia'}


def test_a_language_with_no_page_yet_is_not_offered(app):
    app.write('site.yaml', {**SITE, 'langs': {'it': None, 'de': None}})
    assert set(switch(get(app, ''))) == {'en', 'it'}


def test_the_search_engines_hear_of_pages_that_are_the_same(app):
    said = {'en': f'{HOME}/bread', 'it': f'{HOME}/it/bread', 'x-default': f'{HOME}/bread'}
    assert alternates(get(app, 'bread')) == alternates(get(app, 'it/bread')) == said
    assert alternates(get(app, 'news/oven')) == alternates(get(app, 'it/storia')) == {}


def test_a_form_answers_in_the_language_of_its_page(app):
    def wrong(path):
        action = re.search(r'action="([^"]*_form[^"]*)"', get(app, path)).group(1)
        path, _, query = action.lstrip('/').partition('?')
        reply = routes.handle(app, WebRequest(
            path, method='POST', query=dict(p.split('=') for p in query.split('&') if p), form={},
            headers={'host': 'app.example.com', 'origin': 'https://app.example.com'}))
        return json.loads(reply.body)['fields']['name']
    assert wrong('bread') == 'This is needed.'
    assert wrong('it/bread') == 'Questo serve.'


def test_the_export_holds_every_language(app, tmp_path):
    report = export.export_site(app, tmp_path / 'out')
    italian = (tmp_path / 'out/it/bread/index.html').read_text(encoding='utf-8')
    assert switch(italian) == {'en': '/bread/', 'it': '/it/bread/'}
    assert alternates(italian)['en'] == f'{HOME}/bread/'
    assert 'action="https://app.example.com/_form/order?lang=it"' in italian
    assert f'{HOME}/it/news/' in (tmp_path / 'out/sitemap.xml').read_text(encoding='utf-8')
    assert not [w for w in report.warnings if 'not in the export' in w]


def test_one_language_is_as_it_was(app):
    app.write('site.yaml', {k: v for k, v in SITE.items() if k != 'langs'})
    html = get(app, 'bread')
    assert not switch(html) and not alternates(html) and '?lang=' not in html
    assert '<html lang="en"' in get(app, 'it/bread')


def test_langs_written_as_a_list_is_said(app):
    app.write('site.yaml', {**SITE, 'langs': ['it']})
    with pytest.raises(SiteError, match='langs'):
        routes.build_site(app, '', '').render('')
