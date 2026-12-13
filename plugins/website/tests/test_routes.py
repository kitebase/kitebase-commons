"""
The site in an application, with access control on: the pages are rendered
for the anonymous visitor, and a list reads what the role `website.visitor`
is given.

What has to hold: the visitor reads the rows its record rule lets through and
no other; a table it was given nothing on shows the empty text, the page
still answers; the page of a list comes from the request; the context of the
visitor ends with the page.

    (cd server && uv run pytest -q ../commons/plugins/website/tests)
"""
import importlib.util
import os
import sys
from pathlib import Path

import pytest
import yaml

import kitebase.context
import kitebase.plugins
import kitebase.source
import kitebase.utils
from kitebase.web import WebRequest

COMMONS = Path(__file__).resolve().parents[2]

BENCH_MODEL = {'tables': {
    'Shelf': {'name': 'shelves', 'columns': [
        {'name': 'id', 'type': 'ID'},
        {'name': 'title', 'type': 'String', 'length': 60},
        {'name': 'language', 'type': 'String', 'length': 2}]},
    'Vault': {'name': 'vaults', 'columns': [
        {'name': 'id', 'type': 'ID'},
        {'name': 'secret', 'type': 'String', 'length': 60}]},
}}

# The visitor reads the English shelves only, and nothing of the vault.
BENCH_ACL = {'roles': {'website.visitor': {'grants': [
    {'Shelf.read': {'where': {'language': 'en'}}}]}}}


def page(*lists):
    return {'content': [{'type': 'list', 'query': query, 'empty': 'Nothing here.',
                         'item': {'type': 'card', 'title': '{%s}' % field}, **extra}
                        for query, field, extra in lists]}


SHELVES = ({'table': 'Shelf', 'select': ['id', 'title'], 'order_by': ['title']}, 'title', {})


@pytest.fixture(scope='module')
def app(tmp_path_factory):
    root = tmp_path_factory.mktemp('website')
    bench = root / 'plugins' / 'bench'
    bench.mkdir(parents=True)
    (bench / 'config.yaml').write_text(yaml.safe_dump(
        {'name': 'bench', 'depends_on': ['website', 'acl']}), encoding='utf-8')
    (bench / 'model.yaml').write_text(yaml.safe_dump(BENCH_MODEL), encoding='utf-8')
    (bench / 'acl.yaml').write_text(yaml.safe_dump(BENCH_ACL), encoding='utf-8')
    (root / 'config.yaml').write_text(yaml.safe_dump({
        'name': 'bench',
        'plugins': [{'path': str(COMMONS), 'include': ['users', 'acl', 'website']}, 'plugins'],
        'db_engine': f'sqlite:///{root / "bench.sqlite"}',
        'website': {'base': '/site'},
    }), encoding='utf-8')
    pages = root / 'site' / 'pages'
    pages.mkdir(parents=True)
    (pages / 'index.yaml').write_text(yaml.safe_dump(page(SHELVES)), encoding='utf-8')
    (pages / 'paged.yaml').write_text(yaml.safe_dump(page(
        (SHELVES[0], 'title', {'page_size': 2}))), encoding='utf-8')
    (pages / 'vault.yaml').write_text(yaml.safe_dump(page(
        ({'table': 'Vault', 'select': ['secret']}, 'secret', {}))), encoding='utf-8')

    cwd = os.getcwd()
    os.chdir(root)
    try:
        pm = kitebase.plugins.PluginsManager()
        pm.load_config('config.yaml')
        pm.load_plugins()
        db = kitebase.utils.get_app()
        db.calc_db(pm)
        kitebase.source.Generator(db).generate(filename='bench_model.py')
        spec = importlib.util.spec_from_file_location('website_bench_model', root / 'bench_model.py')
        model = importlib.util.module_from_spec(spec)
        sys.modules['website_bench_model'] = model
        spec.loader.exec_module(model)
        db.initialize_db(pm.config['db_engine'], model)
        with db.get_session() as session:
            for title, language in [('Emma', 'en'), ('Ivanhoe', 'en'), ('Middlemarch', 'en'),
                                    ('Senilità', 'it')]:
                session.add(model.Shelf(title=title, language=language))
            session.add(model.Vault(secret='the combination'))
            session.commit()
        yield db
    finally:
        os.chdir(cwd)


def get(app, path, **query):
    from website.routes import handle
    return handle(app, WebRequest(path, query))


def test_the_visitor_reads_what_its_rule_lets_through(app):
    html = get(app, 'index').body
    assert all(t in html for t in ('Emma', 'Ivanhoe', 'Middlemarch'))
    assert 'Senilità' not in html


def test_a_table_given_nothing_shows_the_empty_text(app):
    reply = get(app, 'vault')
    assert reply.status == 200
    assert 'Nothing here.' in reply.body and 'combination' not in reply.body


def test_the_page_of_a_list_comes_from_the_request(app):
    first, second = get(app, 'paged').body, get(app, 'paged', page='2').body
    assert 'Emma' in first and 'Middlemarch' not in first and 'Page 1 of 2' in first
    assert 'Middlemarch' in second and 'Emma' not in second


def test_the_visitor_context_ends_with_the_page(app):
    get(app, 'index')
    assert kitebase.context.current() is None
