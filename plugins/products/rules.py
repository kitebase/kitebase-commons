"""The rules of the products, on every port that writes them.

A category with products or sub-categories is not deleted: they are moved
first, which is also how two categories are merged. The core refuses a move
that would put a node under itself (kitebase.trees); its path of names is kept
on every write (paths.py).

A product with an alternative unit needs its factor, and the alternative is
another unit than the main one.
"""
import kitebase.utils
from kitebase.flow import on_write
from kitebase.i18n import _


def _models():
    return kitebase.utils.get_app().models


@on_write('ProductCategory')
def category_rules(ctx):
    if ctx.mode != 'delete':
        return
    Category = _models()['ProductCategory']
    node = ctx.record['id']
    if ctx.session.query(Category).filter(Category.parent_id == node).first() is not None:
        ctx.stay(_('The category has sub-categories: move them first'))
    Product = _models()['Product']
    if ctx.session.query(Product).filter(Product.category_id == node).first() is not None:
        ctx.stay(_('The category has products: move them first'))


@on_write('Product')
def product_rules(ctx):
    if ctx.mode == 'delete':
        return
    alt = ctx.record.get('alt_uom_id')
    if alt is None:
        return
    if alt == ctx.record.get('uom_id'):
        ctx.stay(_('The alternative unit must differ from the unit'))
    factor = ctx.record.get('alt_factor')
    if factor is None or float(factor) <= 0:
        ctx.stay(_('An alternative unit needs its factor, greater than zero'))
