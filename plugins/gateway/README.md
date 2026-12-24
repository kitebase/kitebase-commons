# gateway

APIs in the shape of whoever is on the other side, declared in YAML over the operations
of the application: `gateways:` for the programs that call it, `services:` for the APIs
it calls itself.

Kitebase speaks one language: `POST /kitebase/endpoint/<op>`, JSON, a Bearer
token. A barcode reader or the program of a supplier speaks its own, and often
cannot be changed. A gateway translates: a path, the parameters as they arrive,
the envelope the caller expects. What it runs is an operation like any other,
with its permissions, its context and its line in the log: a gateway reads no
data by itself.

## Who calls us: `gateways:`

In a `.yaml` of a plugin:

```yaml
gateways:
  readers:
    prefix: /api/v1            # without it the gateway is declared, not open
    identity: terminal_token   # the default
    reply: command             # the default
    token_hours: 24            # the default
    routes:
      status:
        identity: none
        answer: { version: "1" }
      book:                    # GET /api/v1/book?param1=9780151452903
        operation: query
        params:
          format: records
          query:
            table: Book
            select: [title]
            filters: { conditions: [{ isbn: $param1 }] }
            limit: 1
        value: title
```

| key of a route | |
|---|---|
| `method` | `GET` (the default) or `POST` |
| `operation` | the kitebase operation it runs |
| `params` | its parameters; a string that is all `$name` becomes the value received |
| `value` | the field of the first row to answer; required with `query` |
| `answer` | fixed data, in place of `operation` |
| `identity` | another identity for this route |
| `reply` | another reply for this route |

The values arrive from the query string, a form or a JSON object, in this
order, the last one winning. One inside a JSON has its path, `$order.customer.name`,
with a number for the place in a list, `$lines.0.code`; a whole list or object is
not a value. A value is plain (text, a number, true or false)
and only ever a value: the table, the columns and the operators are those of
the declaration. One that is missing or empty is a 400, unless it is written
`"$name?"`, in quotes: the operation then gets null. A file of a multipart form arrives the
same way, as the `UploadedFile` an upload operation receives.

An operation that answers a `FileResult` sends the file itself, whatever the
reply; a refusal keeps the shape of the reply.

`kitebase check` names what does not hold: an operation that does not exist, a
route without `value:`, two choices that exclude each other.

## Who is calling

Whatever the identity, the answer is a user of kitebase: what a caller may do is the
role of that user, and its name is in the log. Give each caller a user of its own.

| identity | for | what it shows |
|---|---|---|
| `terminal_token` | a device with someone who signs in | a token, from a user and a password |
| `api_key` | another program, that can keep a secret | the key, in a header |
| `signed_body` | a webhook | the signature of what it sends |
| `none` | what anyone may read, with `answer:` only | nothing |

### `terminal_token`

`POST <prefix>/token` with `user` and `password` in the form answers `{token}`,
for a user of the application. The token comes back as `Authorization: Bearer`
or in the field `token` of a form.

- **It opens its own gateway and nothing else**: the endpoints of kitebase and
  the other gateways refuse it, and it refuses the token of a login. A lost
  device does not open the application.
- **The user is read again on every request**: an account switched off, or a
  role taken away, counts at once. Changing the password does not end a token
  already given, which lasts `token_hours`.
- **It is signed with a key derived from the `SECRET_KEY`** of the application:
  changing that one ends every token.

### The secrets of the callers

`api_key` and `signed_body` read `secrets/gateways.yaml`, by gateway and by user:

```yaml
shop:
  webshop: a-long-random-text      # who shows it is the user webshop
  partner: [the-new-one, the-old]  # both are good while the caller changes it
```

The file is read at every request: a secret taken away stops at once, with no restart.
To make one:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### `api_key`

```yaml
gateways:
  shop:
    prefix: /api/shop
    identity: api_key
    key: { header: Authorization, prefix: Bearer }   # the default is {header: X-Api-Key}
```

The key travels with every request, so the address must be https. It is never taken
from the URL, which every log on the way keeps. A page in a browser cannot keep a key,
since whoever looks at the page reads it: what a visitor sends goes through a form of
the `website` plugin.

### `signed_body`

```yaml
gateways:
  forms:
    prefix: /hooks/forms
    identity: signed_body
    signature: { header: X-Signature, prefix: "sha256=", timestamp: X-Timestamp }
    routes:
      submitted:
        method: POST
        operation: crm_request_send
        params: { name: $submission.contact.name, message: $submission.answers.0.text }
```

The signature is an HMAC SHA-256 of the body with the shared secret.

| key of `signature` | |
|---|---|
| `header` | where the signature is; required |
| `prefix` | what stands before it |
| `encoding` | `hex` (the default) or `base64` |
| `timestamp` | the header with the seconds of the epoch: `<timestamp>.<body>` is then what is signed |
| `tolerance` | how many seconds old the request may be, 300 |

Only the body is signed, so the query string is ignored, and a request without a body
or with a multipart form is refused. A service that signs in another shape wants an
identity of its own (below).

**The same request can arrive twice.** A service sends again what it believes lost, and
whoever reads a request on the way can repeat it: within `tolerance` with a timestamp,
forever without one. An operation that must not run twice recognizes what it has
already seen, by the id the service gives to the event.

### What the server in front does

Nothing here slows down whoever tries passwords or keys, nor bounds the size of a
request: a gateway open to the Internet wants both in nginx, `limit_req` and
`client_max_body_size`.

### The answer: `command`

`{"success": true, "value": ..., "message": ...}`, or `{"success": false,
"error": true, "message": ...}` with the HTTP status that says the same: 400 a
wrong parameter, 401 the token, 403 a permission, 404 no row, 405 the method,
500 a failure, whose details stay in the log.

### Others

A plugin adds an identity or a reply by name, and a gateway names it:

```python
from gateway.strategies import add_identity, add_reply

add_identity('partner_token', identify)     # identify(app, gateway, request) -> context
add_reply('plain', answer, refuse)          # each returns a WebReply
```

An identity whose token says more than the user is made of the pieces of
`terminal_token`: `log_in`, `issue`, `redeem` and `user_context`.

## Whom we call: `services:`

```yaml
services:
  supplier:
    label: The supplier                 # how the messages call it
    url: https://api.example.com/v1
    key: { header: X-Api-Key }          # secrets/services.yaml, `supplier:`
    requests:
      supplier_stock:                   # a kitebase operation, callable like any other
        access: Product.read
        path: /stock
        query: { q: $text }
        rows: result.items
        columns: { code: partNumber, qty: quantity, price: prices.0.amount }
      supplier_order:
        access: Product.update
        method: POST
        path: /orders
        body: { lines: [{ part: $code, qty: $qty }] }
```

Each request is an operation under its own name, with its own permission: a button, a
command or a report calls `supplier_stock` as it would any other, and does not know that
a network is behind it. Code of the server skips the envelope:

```python
from gateway.services import ask
rows = ask('supplier_stock', text='paper')      # checks no permission: the caller did
```

| key of a service | |
|---|---|
| `url` | the address, required; the requests add their path to it |
| `label` | its name in the messages |
| `key` | where the key goes: `{header: X-Api-Key}`, `{header: Authorization, prefix: Bearer}` or `{query: apikey}` |
| `headers` | fixed headers |
| `timeout` | seconds without an answer, 10 |

| key of a request | |
|---|---|
| `access` | the permission it asks, required |
| `method` | `GET` (the default) or `POST` |
| `path` | with `{name}` for a value inside it |
| `query`, `body` | with `$name` for a value; `body` is sent as JSON |
| `rows` | where the list is in the answer, `result.items`; `""` when the answer is the list. Without it the answer is one record |
| `columns` | our name for each field: its path; without it the answer stays as it comes |
| `doc` | what the catalogue of the operations says of it |

The key is in `secrets/services.yaml`, one line per service (`supplier: the-key`).
Neither the key nor the values are logged: a line says the service, the request, the
outcome and how long it took.

**Whoever calls gives values, never an address.** The host and the path are those of the
declaration, a value stays inside its piece of the path, and a redirect to another host
is refused, since the key would go with it.

**What goes wrong is said in words**: no answer in time, not reachable, too many
requests, the key not accepted, nothing found. A `GET` that did not get through is tried
once more; a `POST` never is, because it may have been done. An answer over 10 MB is
refused.

`kitebase check` names a request without `access:`, a missing key, a key that would travel
over http.

## Trying it

The demo of this repository has a script for each case, in `demo/scripts`, over the
declarations of `demo/plugins/demo_gateways` and `demo_services`:

| | |
|---|---|
| `service_local.py` | a made up supplier on this machine: a key, a list, a POST, and what goes wrong |
| `service_vies.py` | a public service, the European VAT numbers |
| `gateway_key.py` | a shop that asks with a key; the demo has to be running |
| `gateway_webhook.py` | a hosted form with a signed body; the demo has to be running |

## What it does not do

- OAuth2: a service that wants a token to be asked and renewed;
- the quotas of a service, beyond saying that it had too many requests;
- lists: a gateway passes plain values, not the lines of an order.
