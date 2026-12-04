# taxes

The codes a line is taxed with: a code, a rate, a category, and for a line not
taxed the legal reference that explains why. How a code reaches a line (the
product's default, the regime of the partner and of the document) belongs to
the documents; a country's own rules to a plugin of that country.

It depends only on `common`. Menu-silent like the rest of the commons.

## The model

- **TaxCode**: `code`, `name`, `rate`, `category`, `legal_reference`;
  Archivable, since a code out of use stays on the documents that carry it.
- **category** is the closed set of the European standard EN 16931 (UBL,
  Peppol): `S` standard rate, `Z` zero rated, `E` exempt, `AE` reverse charge,
  `K` intra-community supply, `G` export, `O` outside the scope. The concepts
  hold everywhere. A rule is written on the side of `S`: a regime maps the taxed
  lines and leaves the others as they are.
- The rule of the table: a code at `S` has a rate above zero, every other
  category has none.
- **legal_reference** is printed in place of the name on a line not taxed: the
  VAT directive (art. 226) and most laws ask for it.

## Beside it

- `taxes_products`: a default code for sales and one for purchases on
  `Product` and on `ProductCategory`; the category proposes them to its
  products like its units.
- `taxes_it`: Italy. The `nature` of a line at zero (N1 to N7), required on a
  code that taxes nothing, and a starting set of codes in `seed/base`, to check
  with whoever keeps the company's books.
