"""The endpoints of the products.

    products_category_defaults   what a category proposes to a product, for
                                 the form (`on_change` on the category)
"""
from decimal import Decimal
from typing import Any, Dict

import kitebase.utils
from kitebase.endpoints import endpoint

from products.api import category_defaults


@endpoint('products_category_defaults', access='ProductCategory.read')
def products_category_defaults(data: Dict[str, Any]) -> Dict[str, Any]:
    """The values of the category (`category_id`) a product takes.

    For a new product (no `id`) every value the category holds; for a saved
    one only those its stored row leaves empty, so changing the category
    never overwrites what was chosen by hand. A value the category leaves
    empty is not sent, and the form keeps what it has.
    """
    app = kitebase.utils.get_app()
    category_id = data.get('category_id')
    if category_id in (None, ''):
        return {'status': 'success', 'data': {}}
    with app.get_session() as session:
        category = session.get(app.models['ProductCategory'], category_id)
        if category is None:
            return {'status': 'success', 'data': {}}
        values = {c: getattr(category, c, None) for c in category_defaults()}
        values = {c: v for c, v in values.items() if v is not None}
        product_id = data.get('id')
        if product_id not in (None, '') and values:
            stored = session.get(app.models['Product'], product_id)
            if stored is not None:
                values = {c: v for c, v in values.items() if getattr(stored, c, None) is None}
    return {'status': 'success', 'data': {c: float(v) if isinstance(v, Decimal) else v
                                          for c, v in values.items()}}
