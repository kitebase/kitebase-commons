"""
Tax codes, written through the db port, with the Italian plugin and the bridge
to the products.

What has to hold: a code at the standard rate has a rate, every other category
taxes nothing; in Italy a code that taxes nothing says its nature; a category
proposes its tax codes to its products as it does its units.

    (cd commons/demo && uv run pytest -q ../plugins/taxes/tests)
"""
from kitebase.endpoints import CommandDispatcher


def send(table, method, data=None, **more):
    return CommandDispatcher().send({'operation': 'db', 'parameters': {
        'table': table, 'method': method, **({'data': data} if data is not None else {}), **more}})


def ok(result):
    assert result['status'] == 'success', result
    return result['data']


def code(app, value):
    TaxCode = app.models['TaxCode']
    with app.get_session() as s:
        return s.query(TaxCode).filter_by(code=value).one().id


def test_the_italian_codes_of_the_seed_are_there(app):
    TaxCode = app.models['TaxCode']
    with app.get_session() as s:
        rows = {r.code: (float(r.rate), r.category, r.nature) for r in s.query(TaxCode)}
    assert rows['22'] == (22.0, 'S', None)
    assert rows['NI8C'] == (0.0, 'Z', 'N3.5')


def test_a_standard_rate_needs_a_rate(app):
    result = send('TaxCode', 'create', {'code': 'X0', 'name': 'Nothing', 'rate': 0, 'category': 'S'})
    assert result['status'] == 'error' and 'above zero' in result['message']


def test_another_category_taxes_nothing(app):
    result = send('TaxCode', 'create', {'code': 'X1', 'name': 'Odd', 'rate': 10,
                                        'category': 'E', 'nature': 'N4'})
    assert result['status'] == 'error' and 'tax nothing' in result['message']


def test_in_italy_a_zero_rate_says_its_nature(app):
    result = send('TaxCode', 'create', {'code': 'X2', 'name': 'Exempt', 'rate': 0, 'category': 'E'})
    assert result['status'] == 'error' and 'nature' in result['message']
    ok(send('TaxCode', 'create', {'code': 'X2', 'name': 'Exempt', 'rate': 0, 'category': 'E',
                                  'nature': 'N4', 'legal_reference': 'Art. 10'}))


def test_a_category_proposes_its_tax_codes(app):
    category = ok(send('ProductCategory', 'create', {
        'code': 'B', 'name': 'Books', 'sale_tax_id': code(app, '4'),
        'purchase_tax_id': code(app, '4')}))['id']
    answer = ok(CommandDispatcher().send({'operation': 'products_category_defaults',
                                          'parameters': {'category_id': category}}))
    assert answer == {'sale_tax_id': code(app, '4'), 'purchase_tax_id': code(app, '4')}
