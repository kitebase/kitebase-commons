"""
Products, their units and their categories, written through the db port.

What has to hold: a category knows its path of names, and its branch follows
when it is renamed or moved; a category with products or sub-categories is
not deleted; a filter on the category takes its branch; a product with an
alternative unit has a factor; a category proposes its units to a new product,
and to a saved one only where it has none.

    (cd commons/demo && uv run pytest -q ../plugins/products/tests)
"""
from kitebase.endpoint_db import db_query
from kitebase.endpoints import CommandDispatcher


def send(table, method, data=None, **more):
    return CommandDispatcher().send({'operation': 'db', 'parameters': {
        'table': table, 'method': method, **({'data': data} if data is not None else {}), **more}})


def ok(result):
    assert result['status'] == 'success', result
    return result['data']


def category(code, name, parent=None, **more):
    return ok(send('ProductCategory', 'create',
                   {'code': code, 'name': name, 'parent_id': parent, **more}))['id']


def full_names(app):
    Category = app.models['ProductCategory']
    with app.get_session() as s:
        return sorted(r.full_name for r in s.query(Category))


def uom(app, code):
    UoM = app.models['UoM']
    with app.get_session() as s:
        return s.query(UoM).filter_by(code=code).one().id


# -- Units -----------------------------------------------------------------------

def test_the_units_of_the_seed_are_there(app):
    UoM = app.models['UoM']
    with app.get_session() as s:
        units = {r.code: r.decimals for r in s.query(UoM)}
    assert units['PCS'] == 0 and units['KG'] == 3


# -- Categories ------------------------------------------------------------------

def test_a_category_knows_its_path(app):
    paper = category('P', 'Paper')
    category('PC', 'Coated', paper)
    assert full_names(app) == ['Paper', 'Paper / Coated']


def test_a_renamed_node_carries_its_branch(app):
    paper = category('P', 'Paper')
    coated = category('PC', 'Coated', paper)
    category('PCG', 'Gloss', coated)
    ok(send('ProductCategory', 'update', {'name': 'Papers'}, id=paper))
    assert full_names(app) == ['Papers', 'Papers / Coated', 'Papers / Coated / Gloss']


def test_a_moved_node_carries_its_branch(app):
    paper = category('P', 'Paper')
    coated = category('PC', 'Coated', paper)
    category('PCG', 'Gloss', coated)
    office = category('O', 'Office')
    ok(send('ProductCategory', 'update', {'parent_id': office}, id=coated))
    assert full_names(app) == ['Office', 'Office / Coated', 'Office / Coated / Gloss', 'Paper']


def test_the_path_is_kept_on_a_write_that_skips_the_rules(app):
    """A seed or an import writes through the ORM: the path follows all the same."""
    Category = app.models['ProductCategory']
    with app.get_session() as s:
        paper = Category(code='P', name='Paper')
        s.add(paper)
        s.flush()
        s.add(Category(code='PC', name='Coated', parent_id=paper.id))
        s.commit()
    assert full_names(app) == ['Paper', 'Paper / Coated']


def test_a_node_is_not_moved_under_its_branch(app):
    paper = category('P', 'Paper')
    coated = category('PC', 'Coated', paper)
    result = send('ProductCategory', 'update', {'parent_id': coated}, id=paper)
    assert result['status'] == 'error'


def test_a_category_with_sub_categories_is_not_deleted(app):
    paper = category('P', 'Paper')
    category('PC', 'Coated', paper)
    result = send('ProductCategory', 'delete', id=paper)
    assert result['status'] == 'error' and 'sub-categories' in result['message']


def test_a_category_with_products_is_not_deleted(app):
    paper = category('P', 'Paper')
    ok(send('Product', 'create', {'code': 'A4', 'name': 'A4 sheet', 'category_id': paper}))
    result = send('ProductCategory', 'delete', id=paper)
    assert result['status'] == 'error' and 'products' in result['message']


def test_an_empty_leaf_is_deleted(app):
    paper = category('P', 'Paper')
    coated = category('PC', 'Coated', paper)
    ok(send('ProductCategory', 'delete', id=coated))
    assert full_names(app) == ['Paper']


def test_a_filter_on_the_category_takes_its_branch(app):
    paper = category('P', 'Paper')
    coated = category('PC', 'Coated', paper)
    office = category('O', 'Office')
    for code, cat in (('A4', paper), ('GL', coated), ('PEN', office)):
        ok(send('Product', 'create', {'code': code, 'name': code, 'category_id': cat}))
    rows = ok(db_query({'format': 'records', 'query': {
        'table': 'Product', 'select': ['code'], 'order_by': ['code'],
        'filters': {'conditions': [{'category_id': ['under', paper]}]}}}))
    assert [r['code'] for r in rows] == ['A4', 'GL']


# -- Products --------------------------------------------------------------------

def test_a_product_is_goods_unless_said(app):
    pid = ok(send('Product', 'create', {'code': 'A4', 'name': 'A4 sheet'}))['id']
    assert ok(send('Product', 'get', id=pid))['kind'] == 'goods'


def test_an_alternative_unit_needs_its_factor(app):
    result = send('Product', 'create', {'code': 'A4', 'name': 'A4 sheet',
                                        'uom_id': uom(app, 'PCS'), 'alt_uom_id': uom(app, 'BOX')})
    assert result['status'] == 'error' and 'factor' in result['message']


def test_the_alternative_unit_is_another_unit(app):
    pcs = uom(app, 'PCS')
    result = send('Product', 'create', {'code': 'A4', 'name': 'A4 sheet', 'uom_id': pcs,
                                        'alt_uom_id': pcs, 'alt_factor': 10})
    assert result['status'] == 'error' and 'differ' in result['message']


def test_a_product_with_its_alternative_unit(app):
    pid = ok(send('Product', 'create', {'code': 'A4', 'name': 'A4 sheet',
                                        'uom_id': uom(app, 'PCS'), 'alt_uom_id': uom(app, 'BOX'),
                                        'alt_factor': 500}))['id']
    assert float(ok(send('Product', 'get', id=pid))['alt_factor']) == 500


# -- What a category proposes ----------------------------------------------------

def defaults(**data):
    return ok(CommandDispatcher().send({'operation': 'products_category_defaults',
                                        'parameters': data}))


def test_a_category_proposes_its_units_to_a_new_product(app):
    paper = category('P', 'Paper', uom_id=uom(app, 'PCS'), alt_uom_id=uom(app, 'BOX'),
                     alt_factor=500)
    assert defaults(category_id=paper) == {'uom_id': uom(app, 'PCS'),
                                           'alt_uom_id': uom(app, 'BOX'), 'alt_factor': 500.0}


def test_a_saved_product_takes_only_what_it_lacks(app):
    paper = category('P', 'Paper', uom_id=uom(app, 'PCS'), alt_uom_id=uom(app, 'BOX'),
                     alt_factor=500)
    pid = ok(send('Product', 'create', {'code': 'A4', 'name': 'A4 sheet',
                                        'uom_id': uom(app, 'KG')}))['id']
    assert defaults(id=pid, category_id=paper) == {'alt_uom_id': uom(app, 'BOX'),
                                                   'alt_factor': 500.0}


def test_a_category_that_proposes_nothing_sends_nothing(app):
    assert defaults(category_id=category('P', 'Paper')) == {}
    assert defaults(category_id=None) == {}
