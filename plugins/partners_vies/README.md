# partners_vies

The name and the address of a partner from its European VAT number: a button inside the
VAT number of the partner form, or F4 on the field.

It asks VIES, the register of the European Commission, which is public and wants no key.
What it finds fills the form, and the person saves after reading it; what the form
already holds is replaced only after a question.

## Using it

```yaml
plugins:
  - path: ../../commons/plugins
    include: [partners, partners_vies]
```

Nothing to configure. The country is the prefix of the number (`IT01234567890`), else the
country of the partner, else that of the company, where the `company` settings say it.

An application with a partner form of its own adds the button to its field:

```yaml
- name: vat_number
  buttons:
    - { id: vies, label: Name and address from the VAT number, icon: search-check,
        endpoint: partner_from_vat, proposal: true }
```

## What to expect

- **Not every good number is in VIES**: it knows who trades with other countries of the
  Union. One that is not there is said to be not there, never to be wrong, and nothing
  stops the person from saving it.
- **Some countries give only the validity**, Germany among them: the message says so and the
  form stays as it is.
- **The address is taken apart only for Italy** (street, postal code, city, province). For
  the others it stays whole in the street, and the person divides it.
- **It needs the network**, and the register of each country has its hours: when it does
  not answer, the message says to try later.
- The number asked leaves the application, for the European Commission.

The request is in `services.yaml`, made with the `gateway` plugin; `vies.py` turns the
answer into the fields of a partner.
