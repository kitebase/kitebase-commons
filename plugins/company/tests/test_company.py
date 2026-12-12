"""
The company plugin on an application: the group of settings, the details read
as one record, the items a country plugin adds, the page and the translation.

The application is built once for the module: common, settings and company,
plus `country`, written here, which adds an item to the group as an Italian
plugin would.

    (cd commons/demo && uv run pytest -q ../plugins/company/tests)
"""
import importlib.util
import os
import sys
from pathlib import Path

import pytest
import yaml

import kitebase.plugins
import kitebase.source
import kitebase.utils
from kitebase.diagnostics import run_checks
from kitebase.i18n import use_locale
from kitebase.server_utils import handle_generic_endpoint

COMMONS = Path(__file__).resolve().parents[2]

COUNTRY_SETTINGS = {'settings': {'company': {'items': [
    {'name': 'rea', 'type': 'ShortStr', 'label': 'REA', 'help': 'The number in the register of companies'},
]}}}

ADMIN = {'username': 'admin', 'id': 1, 'is_admin': True}


@pytest.fixture(scope='module')
def app(tmp_path_factory):
    root = tmp_path_factory.mktemp('companyapp')
    country = root / 'plugins' / 'country'
    country.mkdir(parents=True)
    (country / 'config.yaml').write_text(
        yaml.safe_dump({'name': 'country', 'depends_on': ['company']}), encoding='utf-8')
    (country / 'settings.yaml').write_text(yaml.safe_dump(COUNTRY_SETTINGS), encoding='utf-8')
    (root / 'config.yaml').write_text(yaml.safe_dump({
        'name': 'companyapp',
        'plugins': [{'path': str(COMMONS), 'include': ['common', 'settings', 'company']}, 'plugins'],
        'db_engine': f'sqlite:///{root / "company.sqlite"}',
    }), encoding='utf-8')

    cwd = os.getcwd()
    os.chdir(root)
    try:
        pm = kitebase.plugins.PluginsManager()
        pm.load_config('config.yaml')
        pm.load_plugins()
        db = kitebase.utils.get_app()
        db.calc_db(pm)
        kitebase.source.Generator(db).generate(filename='company_model.py')
        spec = importlib.util.spec_from_file_location('company_model', root / 'company_model.py')
        model = importlib.util.module_from_spec(spec)
        sys.modules['company_model'] = model
        spec.loader.exec_module(model)
        db.initialize_db(pm.config['db_engine'], model)
        yield db
    finally:
        os.chdir(cwd)


@pytest.fixture(autouse=True)
def clean(app):
    with app.get_session() as s:
        s.query(app.models['Setting']).delete()
        s.commit()


def call(operation, data):
    return handle_generic_endpoint(kitebase.utils.get_app().dispatcher, operation, data, ADMIN)


def identity():
    from company.identity import identity as read
    return read()


def test_with_nothing_set_every_key_is_there_and_empty(app):
    details = identity()
    assert list(details)[:4] == ['name', 'trade_name', 'address', 'city']
    assert set(details.values()) == {None}


def test_the_values_set_in_the_form_are_read_back(app):
    res = call('set_settings', {'group': 'company', 'values': {
        'name': 'Example Trading Ltd', 'vat_number': '00000000000', 'city': 'Springfield'}})
    assert res['status'] == 'success', res
    details = identity()
    assert (details['name'], details['vat_number'], details['city']) == (
        'Example Trading Ltd', '00000000000', 'Springfield')
    assert details['trade_name'] is None


def test_an_item_a_country_plugin_adds_is_read_with_the_others(app):
    call('set_settings', {'group': 'company', 'values': {'rea': 'PN-12345'}})
    details = identity()
    assert list(details)[-1] == 'rea' and details['rea'] == 'PN-12345'


def test_the_group_speaks_the_language_of_the_request(app):
    app.plugins.load_all_locales()    # as the server does when it starts
    with use_locale('it'):
        res = call('get_settings', {'group': 'company'})
    assert res['data']['label'] == 'Intestatario'
    labels = {i['name']: i['label'] for i in res['data']['items']}
    assert (labels['name'], labels['vat_number'], labels['zip']) == ('Ragione sociale', 'Partita IVA', 'CAP')


def test_the_application_checks_clean(app):
    issues = [i for i in run_checks(app) if i['severity'] in ('error', 'warning')]
    assert issues == []
