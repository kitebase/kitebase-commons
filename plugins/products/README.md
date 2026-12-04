# products

What a business sells and buys, as one table every process points at: the
identity and the code, the kind, the unit of measure with one alternative, and
a category in a tree. Nothing else: prices, taxes, stock, production add their
columns here from their own plugins.

It depends only on `common`. Like the rest of the commons it is menu-silent:
it draws pages, and the application puts them in its menu. The demo does it in
`demo_products`.

## The model

- **Product**: `code` is what people type and print, unique but changeable,
  since every document points at the `id`. `kind` is `goods` or `service`, the
  one discriminator every consumer reads; it says what is counted, not what is
  allowed. A product is Archivable.
- **UoM**: a unit, by `code` (`PCS`, `KG`, `H`), with the `decimals` a quantity
  in it has. The seed (`seed/base`) brings the common ones; an application
  renames them (an Italian install often writes `PZ` for pieces).
- **ProductCategory**: a tree (`tree: parent_id`). Each category knows its
  `full_name`, "Paper / Copy paper", kept on every write by any port
  (`paths.py`): what the combobox shows and a search matches.

## Units

Everything that is summed or valued lives in the product's unit (`uom_id`):
quantity, stock, cost, price. The alternative unit is only how a line is
written, with one direction for the factor:

    1 alternative unit = alt_factor units           (1 box = 2500 sheets)

A product with an alternative unit needs its factor, and the alternative is
another unit.

## The tree of categories

A filter on a category takes its branch with the core's `under`:

```json
{"category_id": ["under", 3]}
```

and the rule editor offers "is under" on the category. A category with
products or sub-categories is not deleted: move them first, which is also how
two categories are merged. A move that would put a node under itself is
refused by the core.

One category per product, because a sum by group wants each product in one
group only. Other ways of grouping are tags, or an axis the application
declares: a foreign key from `Product` to a registry of its own (brand, line),
which gives filters and grouping without anything to build.

Tags, from the `tags` plugin, are declared by whoever wants them:

```yaml
tables:
  ProductTag:
    name: product_tags
    mixins: [TagVocabulary]
  ProductTagLink:
    name: product_tag_links
    many_to_many:
      target1: { table: Product.id, column: product_id, collection: tags, field: true }
      target2: { table: ProductTag.id, column: tag_id }
```

## What a category proposes

The units a category holds are proposed to a product when its category is
chosen in the form (`on_change`, endpoint `products_category_defaults`): all
of them to a new product, and to a saved one only those it lacks, so a change
of category never overwrites what was chosen by hand. A plugin that adds a
column to both tables registers it, and the form proposes it too:

```python
from products.api import category_default
category_default('sale_tax_id')
```

## The lists

`product_list` joins the category and the unit for its columns; a list of an
application that takes `views.product_table` gives its source the same joins.
