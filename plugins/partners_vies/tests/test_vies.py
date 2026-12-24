"""
What VIES knows of a partner, proposed to its form.

What has to hold: an empty form is filled, and one with something in it asks
before losing it; the country comes from the prefix, from the partner or from
the company; a number VIES does not have is not called wrong; a country that
keeps its names to itself fills nothing; a register that is down is said to be
down. The answers are those of VIES, given here without the network.

    (cd server && uv run pytest -q ../commons/plugins/partners_vies/tests)
"""
import importlib.util
import os
import sys
from pathlib import Path

import pytest
import yaml

import kitebase.source
import kitebase.utils

COMMONS = Path(__file__).resolve().parents[2]
ITALIAN = {'valid': True, 'outcome': 'VALID', 'name': 'EXAMPLE  S.R.L.',
           'address': "VIA DELL'ESEMPIO 1 \n33100 SAN DANIELE UD\n"}


@pytest.fixture(scope='module')
def app(tmp_path_factory):
    root = tmp_path_factory.mktemp('vies')
    (root / 'config.yaml').write_text(yaml.safe_dump({
        'name': 'bench', 'plugins': [{'path': str(COMMONS), 'include': ['partners_vies', 'company']}],
        'db_engine': f'sqlite:///{root / "bench.sqlite"}'}), encoding='utf-8')
    cwd = os.getcwd()
    os.chdir(root)
    try:
        db = kitebase.utils.get_app().declare('config.yaml')
        kitebase.source.Generator(db).generate(filename='bench_model.py')
        spec = importlib.util.spec_from_file_location('vies_bench_model', root / 'bench_model.py')
        model = importlib.util.module_from_spec(spec)
        sys.modules['vies_bench_model'] = model
        spec.loader.exec_module(model)
        db.initialize_db(db.plugins.config['db_engine'], model)
        yield db
    finally:
        os.chdir(cwd)


@pytest.fixture
def propose(app, monkeypatch):
    """propose(values, said, answers) -> the reply; `propose.asked`, what left for VIES"""
    import partners_vies.vies as vies

    def send(values, said=ITALIAN, answers=None):
        def ask(operation, **sent):
            send.asked.append((sent['country'], sent['number']))
            return said
        monkeypatch.setattr(vies, 'ask', ask)
        return app.call('partner_from_vat', {'tree': {'id': -1, 'values': values},
                                             'answers': answers or {}}, context={'id': 1, 'is_admin': True})
    send.asked = []
    return send


def test_an_empty_form_is_filled(propose):
    reply = propose({'vat_number': 'IT 001.234-56789'})
    assert propose.asked == [('IT', '00123456789')]
    assert reply['data']['values'] == {
        'name': 'EXAMPLE S.R.L.', 'address': "VIA DELL'ESEMPIO 1", 'zip': '33100',
        'city': 'SAN DANIELE', 'state': 'UD', 'country': 'IT'}


def test_what_the_form_has_is_replaced_only_if_the_person_says_so(propose):
    typed = {'vat_number': 'IT1', 'name': 'Example', 'country': 'Italy'}
    question = propose(typed)['$flow']['ask']
    assert 'EXAMPLE S.R.L.' in question['text'] and '(Example)' in question['text']
    assert propose(typed, answers={question['key']: False})['data'] == {}
    values = propose(typed, answers={question['key']: True})['data']['values']
    assert values['name'] == 'EXAMPLE S.R.L.' and 'country' not in values


def test_the_same_data_ask_nothing(propose):
    same = {'vat_number': 'IT1', 'name': 'EXAMPLE S.R.L.', 'country': 'IT'}
    assert 'name' not in propose(same)['data']['values']


@pytest.mark.parametrize('values, asked', [
    ({'vat_number': 'de123456789', 'country': 'IT'}, ('DE', '123456789')),
    ({'vat_number': '00123456789', 'country': 'it'}, ('IT', '00123456789')),
    ({'vat_number': 'GR123', 'country': None}, ('EL', '123')),
    ({'vat_number': 'B12345678', 'country': 'ES'}, ('ES', 'B12345678'))])
def test_where_the_country_comes_from(propose, values, asked):
    propose(values, {**ITALIAN, 'valid': False, 'outcome': 'INVALID'})
    assert propose.asked == [asked]


def test_the_country_of_the_company_is_the_last_resort(propose, monkeypatch):
    import partners_vies.vies as vies
    assert propose({'vat_number': '00123456789'})['code'] == 422 and propose.asked == []
    monkeypatch.setattr(vies, '_own_country', lambda: 'IT')
    propose({'vat_number': '00123456789'})
    assert propose.asked == [('IT', '00123456789')]


@pytest.mark.parametrize('number', [None, '', ' - '])
def test_without_a_number_nothing_leaves(propose, number):
    assert propose({'vat_number': number})['code'] == 422 and propose.asked == []


def test_a_number_it_does_not_have_is_not_called_wrong(propose):
    reply = propose({'vat_number': 'IT1'}, {**ITALIAN, 'valid': False, 'outcome': 'INVALID'})
    assert reply['code'] == 422 and 'does not have IT1' in reply['message']


def test_a_register_that_is_down(propose):
    reply = propose({'vat_number': 'IT1'}, {**ITALIAN, 'valid': False, 'outcome': 'MS_UNAVAILABLE'})
    assert reply['code'] == 503 and 'IT' in reply['message']


def test_a_country_that_gives_no_name(propose):
    reply = propose({'vat_number': 'DE1', 'name': 'Mine'},
                    {'valid': True, 'outcome': 'VALID', 'name': '---', 'address': '---'})
    assert reply['data'] == {} and 'DE1 is valid' in reply['$flow']['info'][0]


def test_an_address_of_another_country_stays_whole(propose):
    values = propose({'vat_number': 'FR1'}, {**ITALIAN, 'address': '1 RUE EXEMPLE\n75001 PARIS'})['data']['values']
    assert values['address'] == '1 RUE EXEMPLE, 75001 PARIS' and not values['city']


def test_an_address_is_replaced_whole(propose):
    before = {'vat_number': 'FR1', 'address': 'VIA ROMA 1', 'zip': '33100', 'city': 'UDINE', 'state': 'UD',
              'country': 'IT'}
    said = {**ITALIAN, 'address': '1 RUE EXEMPLE\n75001 PARIS'}
    question = propose(before, said)['$flow']['ask']
    assert '(VIA ROMA 1, 33100, UDINE, UD, IT)' in question['text'] and 'None' not in question['text']
    values = propose(before, said, {question['key']: True})['data']['values']
    assert values == {'name': 'EXAMPLE S.R.L.', 'address': '1 RUE EXEMPLE, 75001 PARIS',
                      'zip': None, 'city': None, 'state': None, 'country': 'FR'}
