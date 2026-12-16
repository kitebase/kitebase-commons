# crm_requests

What people ask before they are anybody's customer: the contacts of a site, a
phone call, a fair. A request waits here until a person has read it, and only then
becomes an opportunity of the `crm`, or is answered, or is put aside.

Nothing a stranger writes reaches the partners by itself. Not even when the email is
that of a partner: anyone can write somebody else's, so the partner is proposed to
the person who reads, and never chosen for them.

## The list

`crmrequest_list` shows the requests nobody has decided on. The application puts it
in its menu, like every page of the commons. On a request:

| command | what it does |
|---|---|
| Make an opportunity | asks whose request it is (the partners with that email, a contact as its company, or a new one), then writes the opportunity with the campaign and the words, and opens it |
| Answered | it was dealt with, and nothing comes of it: a help desk, a question |
| Not wanted | advertising, or a joke |
| Back to the new ones | takes the decision back, except for what is an opportunity already |
| Delete the old ones | deletes those decided on more than some days ago, only the unwanted or all of them, after saying how many. Their opportunities stay |

What is decided on is archived, so the list is what is left to read; "Archive" shows
the rest, each with its state.

A request may also be written by hand, as after a call.

## Letting them in

The endpoint `crm_request_send` takes `name` and `message`, and `email`, `phone`,
`zip`, `city`, `about` when there are. `campaign` is the name of the campaign it
comes from, made the first time it is seen: one for the site, one for the help desk,
and the figures of the CRM tell them apart. It answers nothing.

It wants the permission `crm_requests.send`, which gives nothing to read. For a form
of a site (the plugin `website`) it takes no code:

```yaml
# acl.yaml of the application
roles:
  website.visitor:
    grants: [crm_requests.send]
```

```yaml
# site/forms/contact.yaml
fields:
  - {name: name, label: Your name, required: true}
  - {name: email, type: email, label: Email, required: true}
  - {name: message, type: textarea, label: Message, required: true}
endpoint: crm_request_send
params: {campaign: Website}
```

## Tests

```bash
(cd commons/demo && uv run pytest ../plugins/crm_requests/tests)
```
