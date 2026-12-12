# company

Who runs the system: the legal name, the address, the tax identifiers and the
contacts its documents carry. The user sees the group as "Your details"
("Intestatario" in Italian), since whoever runs the system is not always a
company.

## Settings, not a table

The details are a group of the `settings` plugin, `company`: one value per
item, changed from a form while the program runs, with the help of each item.
A table of one row would need a rule to keep it one, and the partners table
would carry columns that only one of its rows fills.

The items are those every country asks for:

| item | |
|---|---|
| `name`, `trade_name` | the legal name, and the one people know |
| `address`, `city`, `state`, `zip`, `country` | the names of the `Address` type of common |
| `vat_number`, `tax_code` | the tax identifiers |
| `email`, `phone`, `website` | the contacts |

A country plugin adds its own items to the group, in its `settings.yaml`, and
they are read with the others:

```yaml
settings:
  company:
    items:
      - name: rea
        type: ShortStr
        label: REA
        help: "The number in the register of companies"
```

## Reading

```python
from company.identity import identity

details = identity()          # every item of the group, by name
details['vat_number']         # None until the installation sets it
```

## The page

`company_settings` is the form of the group. The plugin brings the page, the
application puts it in its menu:

```yaml
menu_items:
  company: { label: Your details, icon: building-2, parent: configuration,
             action: stack_push, panel: company_settings }
```

## What it is not

The header of the prints is text of its own, `reports.header` in
`config.yaml`: a header is often shorter than the official details, and it is
written to look right on paper.
