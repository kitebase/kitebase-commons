"""What the products offer to other plugins.

    category_default(column)   a column of both ProductCategory and Product
                               that a new product takes from its category
    category_defaults()        the columns registered, in order

The units are the base's own; a plugin that adds a column to both tables
registers it at import, and the form proposes it like the others:

    from products.api import category_default
    category_default('sale_tax_id')
"""
from typing import List

_DEFAULTS: List[str] = ['uom_id', 'alt_uom_id', 'alt_factor']


def category_default(column: str) -> None:
    """Make `column` one of the values a category proposes to its products."""
    if column not in _DEFAULTS:
        _DEFAULTS.append(column)


def category_defaults() -> List[str]:
    return list(_DEFAULTS)
