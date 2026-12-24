"""
Many sites in one application (`website: sites:`).

What has to hold: each folder with a site.yaml is a site under its name, with its own
pages, links and forms, and a name that is not one is not found; a form takes what comes
from the address of its own site and not from that of another; an export is written for
the domain of its site, and sends its forms to the server under the site's name; a command
that does not say which site is told the names.

    (cd commons/demo && uv run pytest -q ../plugins/website/tests)
"""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN.parent))

import kitebase.web                                        # noqa: E402
from kitebase.errors import NotFound                       # noqa: E402
from kitebase.media import Media                           # noqa: E402
from kitebase.web import WebRequest                        # noqa: E402

from website import export, routes                         # noqa: E402
from website.engine import SiteError                       # noqa: E402

BAKERY, GARAGE = 'https://bakery.example.org', 'https://www.garage.example.org'


@pytest.fixture
def app(tmp_path, monkeypatch):
    def write(path, data):
        path = tmp_path / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(data), encoding='utf-8')

    for name, url in (('bakery', BAKERY), ('garage', GARAGE)):
        write(f'sites/{name}/site.yaml', {'title': name.title(), 'url': url})
        write(f'sites/{name}/pages/index.yaml', {'title': name, 'content': [
            {'type': 'richtext', 'text': f'The {name}, [write to us](/contact)'}]})
        write(f'sites/{name}/pages/contact.yaml', {'title': 'Contact', 'content': [
            {'type': 'form', 'form': name}]})
        write(f'sites/{name}/forms/{name}.yaml', {
            'fields': [{'name': 'name', 'label': 'Name'}],
            'mail': {'account': 'office', 'to': f'{name}@example.org', 'subject': 'Hello'}})
    (tmp_path / 'sites/drafts').mkdir()
    media = Media({})
    media.set_signing_key('a key for the test')
    kitebase.web.set_secret('a-secret-for-the-sites-long-enough')
    monkeypatch.setattr(routes, '_SITES', {})
    return SimpleNamespace(media=media, plugins=SimpleNamespace(
        config={'website': {'base': '/sites', 'sites': 'sites',
                            'forms': {'url': 'https://app.example.com/sites'}}},
        resolve_path=lambda p: tmp_path / p, sorted=['website'],
        plugins={'website': SimpleNamespace(plugin_dir=PLUGIN)}))


def get(app, path, **headers):
    return routes.handle(app, WebRequest(path, headers={'host': 'app.example.com', **headers}))


def test_each_folder_is_a_site_under_its_name(app):
    bakery, garage = get(app, 'bakery').body, get(app, 'garage/').body
    assert 'The bakery' in bakery and 'href="/sites/bakery/contact"' in bakery
    assert 'The garage' in garage and '/sites/bakery' not in garage
    for name in ('', 'drafts', 'nowhere', 'bakery/garage'):
        with pytest.raises(NotFound):
            get(app, name)


def test_a_form_is_of_one_site_and_takes_what_comes_from_there(app):
    assert get(app, 'bakery/_form/bakery', origin=BAKERY).status == 200
    assert get(app, 'bakery/_form/bakery', origin=GARAGE).status == 403
    assert get(app, 'garage/_form/garage', origin=GARAGE).status == 200
    with pytest.raises(NotFound):
        get(app, 'garage/_form/bakery', origin=GARAGE)


def test_a_site_yaml_that_cannot_be_read_says_so_and_stops_no_other(app, tmp_path):
    (tmp_path / 'sites/bakery/site.yaml').write_text('title: [', encoding='utf-8')
    reply = get(app, 'bakery')
    assert reply.status == 500 and 'site.yaml' in reply.body
    assert get(app, 'garage').status == 200


def test_an_export_is_at_the_root_of_the_domain_of_its_site(app, tmp_path):
    with routes.choose(app, 'garage'):
        export.export_site(app, tmp_path / 'out')
    home = (tmp_path / 'out/index.html').read_text(encoding='utf-8')
    assert f'{GARAGE}/' in home and 'href="/contact/"' in home and 'bakery' not in home
    assert 'https://app.example.com/sites/garage/_form/garage' in \
        (tmp_path / 'out/contact/index.html').read_text(encoding='utf-8')


def test_a_form_may_be_sent_to_the_domain_of_the_site(app, tmp_path):
    """A path in place of an address: the proxy of each domain passes it on."""
    app.plugins.config['website']['forms'] = {'url': '/sites'}
    with routes.choose(app, 'garage'):
        report = export.export_site(app, tmp_path / 'out')
    assert 'action="/sites/garage/_form/garage"' in \
        (tmp_path / 'out/contact/index.html').read_text(encoding='utf-8')
    assert not [w for w in report.warnings if '_form' in w or 'forms' in w]
    sent = {'host': 'www.garage.example.org', 'origin': GARAGE}
    assert get(app, 'garage/_form/garage', **sent).status == 200


@pytest.mark.parametrize('name, said', [(None, 'which site'), ('nowhere', "no site 'nowhere'")])
def test_a_command_is_told_the_names(app, name, said):
    with pytest.raises(SiteError, match=said) as e:
        with routes.choose(app, name):
            pass
    assert 'bakery, garage' in str(e.value)
    app.plugins.config = {'website': {'folder': 'site'}}
    with pytest.raises(SiteError, match='one only'):
        with routes.choose(app, 'bakery'):
            pass


def test_check_says_what_is_missing_and_what_is_not_heard(app, monkeypatch):
    monkeypatch.setattr(routes.kitebase.access, 'can', lambda permission: False)
    assert routes.check(app) == []
    app.plugins.config['website'].update(sites='nowhere', login={'table': 'Member'})
    assert [i['code'] for i in routes.check(app)] == ['website-no-sites', 'website-sites-login']
