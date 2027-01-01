"""
The site in an application, with access control on: the pages are rendered
for the anonymous visitor, and a list reads what the role `website.visitor`
is given.

What has to hold: the visitor reads the rows its record rule lets through and
no other; a table it was given nothing on shows the empty text, the page
still answers; the page of a list comes from the request; an endpoint is read
when its permission is granted, and shows nothing when it is not; a widget
of the site's own folder draws its endpoint and its classes reach the CSS; the page of
a record is there for the records the visitor may read; the context of the
visitor ends with the page. A member logs in with the frontend table: a page
under access asks the stranger to log in, then shows the member's own rows; a
forged or old cookie, or an account switched off, is a stranger again; a form
from another site and a return address on another site are refused.

    (cd server && uv run pytest -q ../commons/plugins/website/tests)
"""
import importlib.util
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

import kitebase.context
import kitebase.plugins
import kitebase.source
import kitebase.utils
import kitebase.web
from kitebase.transforms import hash_password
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
    'Member': {'name': 'members', 'mixins': ['Credentials'], 'columns': [
        {'name': 'id', 'type': 'ID'},
        {'name': 'name', 'type': 'String', 'length': 60}]},
    'Ticket': {'name': 'tickets', 'columns': [
        {'name': 'id', 'type': 'ID'},
        {'name': 'title', 'type': 'String', 'length': 60},
        {'name': 'member_id', 'foreign_key': {'target': 'Member.id'}}]},
}}

# The visitor reads the English shelves only, nothing of the vault, and may
# call the endpoint of the counts, not the one of the secret.
BENCH_ACL = {
    'permissions': {'bench.counts': {'label': 'Counts'}, 'bench.secret': {'label': 'Secret'}},
    'roles': {'website.visitor': {'grants': [
        {'Shelf.read': {'where': {'language': 'en'}}}, 'bench.counts']},
        'bench.member': {'client': False, 'grants': [
            {'Ticket.read': {'where': {'member_id': '$ctx.member_id'}}}]}}}

MINE = {'access': 'Ticket.read', 'content': [{
    'type': 'list', 'query': {'table': 'Ticket', 'select': ['title'], 'order_by': ['title']},
    'item': {'type': 'card', 'title': '{title}'}}]}

BENCH_ENDPOINTS = '''
from kitebase.endpoints import endpoint


@endpoint('bench_counts', access='bench.counts')
def bench_counts(data):
    return [{'label': 'shelves', 'count': 4}, {'label': 'asked', 'count': data.get('n')}]


@endpoint('bench_secret', access='bench.secret')
def bench_secret(data):
    return [{'label': 'the combination', 'count': 0}]
'''

SHELF_PAGE = {
    'title': '{record.title}',
    'record': {'query': {'table': 'Shelf', 'select': ['id', 'title'],
                         'filters': {'conditions': [{'id': '{path.id}'}]}}},
    'content': [{'type': 'richtext', 'text': 'The shelf {record.title}'}]}


def counts(endpoint):
    return {'content': [{'type': 'list', 'endpoint': endpoint, 'params': {'n': 2},
                         'empty': 'Nothing here.',
                         'item': {'type': 'card', 'title': '{label}: {count}'}}]}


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
    (bench / 'endpoints.py').write_text(BENCH_ENDPOINTS, encoding='utf-8')
    (root / 'config.yaml').write_text(yaml.safe_dump({
        'name': 'bench',
        'plugins': [{'path': str(COMMONS), 'include': ['users', 'acl', 'website']}, 'plugins'],
        'db_engine': f'sqlite:///{root / "bench.sqlite"}',
        'website': {'base': '/site', 'login': {
            'table': 'Member', 'prefix': 'member', 'roles': ['bench.member'],
            'context': {'member_id': 'id', 'name': 'name'}}},
    }), encoding='utf-8')
    pages = root / 'site' / 'pages'
    pages.mkdir(parents=True)
    (pages / 'index.yaml').write_text(yaml.safe_dump(page(SHELVES)), encoding='utf-8')
    (pages / 'paged.yaml').write_text(yaml.safe_dump(page(
        (SHELVES[0], 'title', {'page_size': 2}))), encoding='utf-8')
    (pages / 'vault.yaml').write_text(yaml.safe_dump(page(
        ({'table': 'Vault', 'select': ['secret']}, 'secret', {}))), encoding='utf-8')
    (pages / 'counts.yaml').write_text(yaml.safe_dump(counts('bench_counts')), encoding='utf-8')
    (pages / 'secret.yaml').write_text(yaml.safe_dump(counts('bench_secret')), encoding='utf-8')
    (pages / 'mine.yaml').write_text(yaml.safe_dump(MINE), encoding='utf-8')
    widgets = root / 'site' / 'widgets'
    widgets.mkdir()
    (widgets / 'figures.yaml').write_text(yaml.safe_dump({
        'name': 'Figures', 'endpoint': 'bench_counts',
        'properties': [{'name': 'n', 'type': 'number', 'default': 3}]}), encoding='utf-8')
    (widgets / 'figures.html').write_text(
        '<dl>{% for f in d %}<dt>{{ f.label }}</dt><dd>{{ f.count }}</dd>{% endfor %}</dl>',
        encoding='utf-8')
    (pages / 'figures.yaml').write_text(yaml.safe_dump(
        {'content': [{'type': 'figures', 'n': 5}]}), encoding='utf-8')
    (pages / 'shelves').mkdir()
    (pages / 'shelves' / '[id].yaml').write_text(yaml.safe_dump(SHELF_PAGE), encoding='utf-8')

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
            for name, active in [('anna', True), ('bruno', True), ('carla', False)]:
                session.add(model.Member(name=name.title(), username=name, email=f'{name}@example.org',
                                         password=hash_password(name), is_active=active))
            session.flush()
            members = {m.username: m.id for m in session.query(model.Member)}
            for title, who in [('Anna one', 'anna'), ('Anna two', 'anna'), ('Bruno one', 'bruno'),
                               ('Carla one', 'carla')]:
                session.add(model.Ticket(title=title, member_id=members[who]))
            session.commit()
        kitebase.web.set_secret('a-secret-for-the-bench-long-enough')
        yield db
    finally:
        os.chdir(cwd)


def get(app, path, cookies=None, **query):
    from website.routes import handle
    return handle(app, WebRequest(path, query, cookies=cookies or {}))


def post(app, path, form, origin='http://example.org'):
    from website.routes import handle
    return handle(app, WebRequest(path, method='POST', form=form,
                                  headers={'origin': origin, 'host': 'example.org'}))


def logged(app, username, password=None):
    """The session cookie of a member, after logging in."""
    reply = post(app, '_login', {'username': username, 'password': password or username})
    assert reply.status == 303 and reply.cookies, reply.headers
    value = reply.cookies[0].split(';')[0].split('=', 1)[1]
    return {'kitebase_site': value}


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


def test_an_endpoint_granted_to_the_visitor_is_read(app):
    html = get(app, 'counts').body
    assert 'shelves: 4' in html and 'asked: 2' in html


def test_a_widget_of_the_site_draws_its_endpoint(app):
    from website.css import css_input
    html = get(app, 'figures').body
    assert '<dt>shelves</dt><dd>4</dd>' in html and '<dt>asked</dt><dd>5</dd>' in html
    assert f'@source "{app.plugins.app_root / "site" / "widgets"}";' in css_input(app)


def test_the_tailwind_of_the_client_is_the_one_this_system_runs(tmp_path, monkeypatch):
    """npm writes a shell script and a .cmd side by side: Windows runs the second."""
    from website import css
    monkeypatch.delenv('KITEBASE_TAILWIND', raising=False)
    monkeypatch.setattr(css.shutil, 'which', lambda name: None)
    programs = tmp_path / 'client' / 'node_modules' / '.bin'
    programs.mkdir(parents=True)
    for name in ('tailwindcss', 'tailwindcss.cmd'):
        (programs / name).write_text('', encoding='utf-8')
    bench = SimpleNamespace(plugins=SimpleNamespace(app_root=tmp_path / 'apps' / 'shop'))
    wanted = 'tailwindcss.cmd' if os.name == 'nt' else 'tailwindcss'
    assert css.find_tailwind(bench) == programs / wanted


def test_an_endpoint_not_granted_shows_the_empty_text(app):
    reply = get(app, 'secret')
    assert reply.status == 200
    assert 'Nothing here.' in reply.body and 'combination' not in reply.body


def test_the_page_of_a_record_the_visitor_may_read(app):
    from kitebase.errors import NotFound
    with app.get_session() as session:
        ids = dict(session.execute(app.models['Shelf'].__table__.select()
                                   .with_only_columns(app.models['Shelf'].title,
                                                      app.models['Shelf'].id)).all())
    assert 'The shelf Emma' in get(app, f"shelves/{ids['Emma']}").body
    for missing in (ids['Senilità'], 999, 'abc'):
        with pytest.raises(NotFound):
            get(app, f'shelves/{missing}')


def test_a_page_under_access_asks_the_stranger_to_log_in(app):
    reply = get(app, 'mine')
    assert reply.status == 303 and reply.headers['Location'] == '/site/login?next=/site/mine'
    page = get(app, 'login', next='/site/mine').body
    assert 'action="/site/_login"' in page and 'value="/site/mine"' in page


def test_a_member_sees_their_own_rows(app):
    page = get(app, 'mine', cookies=logged(app, 'anna')).body
    assert 'Anna one' in page and 'Anna two' in page and 'Bruno one' not in page
    assert 'Log out' in page and '>Anna<' in page
    assert 'Bruno one' in get(app, 'mine', cookies=logged(app, 'bruno')).body


def test_a_wrong_password_goes_back_to_the_form(app):
    reply = post(app, '_login', {'username': 'anna', 'password': 'nope', 'next': '/site/mine'})
    assert reply.status == 303 and not reply.cookies
    assert reply.headers['Location'] == '/site/login?error=1&next=/site/mine'


def test_a_forged_or_old_cookie_or_a_closed_account_is_a_stranger(app, monkeypatch):
    cookie = logged(app, 'anna')
    forged = {'kitebase_site': kitebase.web.sign('bruno', 'website.other')}
    assert get(app, 'mine', cookies=forged).status == 303
    issued = int(cookie['kitebase_site'].split('.')[1])
    monkeypatch.setattr(kitebase.web.time, 'time', lambda: issued + 15 * 86400)
    assert get(app, 'mine', cookies=cookie).status == 303
    monkeypatch.undo()
    closed = {'kitebase_site': kitebase.web.sign('carla', 'website.session')}
    assert get(app, 'mine', cookies=closed).status == 303
    assert post(app, '_login', {'username': 'carla', 'password': 'carla'}).cookies == []


def test_forms_and_addresses_of_other_sites_are_refused(app):
    assert post(app, '_login', {'username': 'anna', 'password': 'anna'},
                origin='https://elsewhere.example').status == 403
    reply = post(app, '_login', {'username': 'anna', 'password': 'anna',
                                 'next': 'https://elsewhere.example/'})
    assert reply.headers['Location'] == '/site/'
    out = post(app, '_logout', {})
    assert out.status == 303 and 'Max-Age=0' in out.cookies[0]


def test_check_warns_of_a_site_with_no_access_control_and_of_a_hidden_client(app, monkeypatch):
    from website import routes

    assert routes.check(app) == []
    monkeypatch.setattr(routes.kitebase.access, 'can', lambda permission: True)
    monkeypatch.setitem(app.plugins.config['website'], 'base', '')
    assert [i['code'] for i in routes.check(app)] == ['website-open', 'website-hides-client']
    monkeypatch.setitem(app.plugins.config, 'client', {'role': 'admin'})
    assert [i['code'] for i in routes.check(app)] == ['website-open']
    monkeypatch.setitem(app.plugins.config['website'], 'base', None)
    assert routes.check(app) == []


def test_a_site_under_a_path_has_no_robots_and_a_sitemap_only_with_an_address(app):
    from kitebase.errors import NotFound
    for name in ('robots.txt', 'sitemap.xml'):
        with pytest.raises(NotFound):
            get(app, name)


def test_the_sitemap_of_a_live_site_is_what_a_stranger_may_see(app, monkeypatch):
    from website import routes, search
    monkeypatch.setitem(app.plugins.config['website'], 'url', 'https://example.org/site')
    monkeypatch.setattr(routes, '_SITES', {})
    monkeypatch.setattr(search, '_visits', {})
    text = get(app, 'sitemap.xml', cookies=logged(app, 'anna')).body
    assert '<loc>https://example.org/site/paged</loc>' in text
    assert '/mine' not in text and '/login' not in text
