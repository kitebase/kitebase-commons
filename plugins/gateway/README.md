# gateway

APIs in the shape of whoever calls them, declared in YAML over the operations
of the application.

Kitebase speaks one language: `POST /kitebase/endpoint/<op>`, JSON, a Bearer
token. A barcode reader or the program of a supplier speaks its own, and often
cannot be changed. A gateway translates: a path, the parameters as they arrive,
the envelope the caller expects. What it runs is an operation like any other,
with its permissions, its context and its line in the log: a gateway reads no
data by itself.

## Declaring one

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
order, the last one winning. A value is plain (text, a number, true or false)
and only ever a value: the table, the columns and the operators are those of
the declaration. One that is missing or empty is a 400, unless it is written
`"$name?"`, in quotes: the operation then gets null. A file of a multipart form arrives the
same way, as the `UploadedFile` an upload operation receives.

An operation that answers a `FileResult` sends the file itself, whatever the
reply; a refusal keeps the shape of the reply.

`kitebase check` names what does not hold: an operation that does not exist, a
route without `value:`, two choices that exclude each other.

## Who is calling: `terminal_token`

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

Give a device a user of its own, with a role that grants what its routes read.
Nothing slows down whoever tries passwords, nor bounds the size of a request: a
gateway open to the Internet wants both in the server in front (nginx
`limit_req`, `client_max_body_size`).

`none` is for what anyone may read, and goes with `answer:` only.

## The answer: `command`

`{"success": true, "value": ..., "message": ...}`, or `{"success": false,
"error": true, "message": ...}` with the HTTP status that says the same: 400 a
wrong parameter, 401 the token, 403 a permission, 404 no row, 405 the method,
500 a failure, whose details stay in the log.

## Others

A plugin adds an identity or a reply by name, and a gateway names it:

```python
from gateway.strategies import add_identity, add_reply

add_identity('site_key', identify)          # identify(app, gateway, request) -> context
add_reply('plain', answer, refuse)          # each returns a WebReply
```

An identity whose token says more than the user is made of the pieces of
`terminal_token`: `log_in`, `issue`, `redeem` and `user_context`.
