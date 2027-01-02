# kitebase-commons

The shared plugins of [Kitebase](https://github.com/kitebase/kitebase), a framework for
management applications declared in YAML: the parts that nearly every one of them needs,
from users and partners to a CRM, projects and a document archive, kept out of both the
framework core and any individual customer app. An application takes the ones it wants.

Kitebase is in pre-beta, and [its README](https://github.com/kitebase/kitebase#where-it-stands)
says what that means. Here each plugin says for itself whether it is usable or still
provisional ([What a version says](#what-a-version-says)), and [the demo](#the-demo-app)
shows them together.

The core is *mechanism*: it knows how to turn YAML into models, queries and UI.
This repository is *policy*: what a user is, what a business partner is, which
types are worth having. The two churn at different rates and for different
reasons, which is why they are separate repositories.

## Layout

```
plugins/            the shared root: one directory per subject, each a plugin
  common/             reusable types (ID, Money, Address, Archivable...)
  users/              who signs in, and the change of a password
  acl/                roles declared by the plugins, and what each one grants
  settings/           settings declared by the plugins, changed by the installation
  transient/          rows that expire by themselves
  jobs/               long work that says where it is, and can be stopped
  concurrency/        saves that never overwrite each other in silence
  tags/               free labels on any table, from a vocabulary the users grow
  tables/             every table through its generated list and form, and a seed
  reports/            printing through AndRep
  smtp/               outgoing mail, with the log of what was sent
  partners/           one subject table for every business partner, roles as a set
  partners_vies/      the name and the address of a partner from its VAT number
  persons/            the natural person facet of Partner, opt-in
  products/           products, units of measure, a tree of categories
  taxes/              tax codes, rate, category, legal reference
  taxes_it/           Italian VAT: natures and a starting set of codes
  taxes_products/     default tax codes on products and their categories
  activities/         activities on any record, and the history they make
  crm/                opportunities through the stages of a pipeline
  crm_requests/       what is asked from outside, read before it reaches the CRM
  projects/           projects and their tasks on the project's own stages
  dms/                documents across the filesystem, indexed in the database
  dms_partners/       the documents of a partner
  blog/               posts written as notes of the documents
  gateway/            APIs in the shape of whoever calls, and the services we call
  website/            pages with the application's data, for the people it serves
  webslides/          presentations written as pages of the site
  office/             users, printing, mail and the tables browser, together
demo/               reference app: the office plugins together
documents/          the document archive (dms) on its own
```

`plugins/` is a plugin **root** in the Kitebase sense: every directory below it
holding a `config.yaml` is a plugin, and plugins never nest. `demo/` and
`documents/` sit outside the root on purpose — its own `config.yaml` is an *app* config, and a
root only ever contains plugins.

Boundaries between subjects are enforced by `depends_on:` in each plugin's
`config.yaml`, not by repository boundaries. If a subject ever outgrows this
repository, `git subtree split --prefix=plugins/<name>` extracts it with its
history intact.

## How big a plugin is

A plugin does one thing and holds only what that thing needs. `users` is the
people who sign in and the change of a password, nothing more; `crm` is large
because opportunities, pipelines and campaigns are worth nothing apart. Size is
not a goal: it follows from how closely the parts belong together.

The test for a cut: would an application want one part without the other? Then
they are two plugins. When two of them meet, the link lives in neither:

- **a part only some want** sits beside: `crm_requests` beside `crm`;
- **a bridge** holds only the link: `dms_partners`, `taxes_products`;
- **a facet** adds to a table for whoever chooses it: `persons` on `Partner`;
- **a national variant** sits beside the general plugin: `taxes_it` beside `taxes`;
- **a group** is a plugin of dependencies only, to load several together: `office`.

A table that waits in a plugin for a use nobody has yet is the thing to avoid:
it stays, unread, and blurs the edge of the plugin that carries it.

## What a version says

The `version:` of a plugin says how far along it is:

- **`0.0.x`, provisional**: its tables and its YAML may still change shape;
- **`0.1.0` and up, usable**: it does what it promises, and what is missing can be
  added without breaking the data of who uses it. From there a patch asks nothing
  of who updates, a minor may.

The repository has a number of its own, its tag, which says what it runs with:
commons 0.7.x goes with kitebase 0.7.x. The plugins do not follow it.

## Two readers, one text

Who installs a plugin reads its README; who works with it never will. What both want to know,
why it is there, how one works with it and what it does not do, is in
`help/<lang>/about.md`: the guide and the manual of the application show it in the language of
the user, and the README opens with a link to it. A plugin that adds two fields writes a few
lines, and has its chapter like the others.

## Using the plugins from an application

A plugin root can live anywhere: list it in the app's `config.yaml`, relative
to the app directory. Name what you want from it — dependencies come along, so
`include: [partners]` also brings `common`.

```yaml
plugins:
  - path: ../../commons/plugins
    include: [users, partners]
  - plugins                        # your own root, taken whole
```

Selection is positive by design: plugins added to this repository later stay
inert until an application asks for them by name. Taking the whole root — the
bare-path form — is fine for a root you own, and means your application gains
whatever this repository gains, tables included.

Order matters only for `deep_merge` precedence; dependency order is resolved
from `depends_on:`.

Plugins that ship a query behavior must have it registered by the app, so the
core stays agnostic:

```python
from common.model import Archivable
app.add_query_behavior(Archivable)
```

## The demo app

`demo/` exists so the shared plugins have somewhere to be exercised and shown
without dragging in a real customer application. It points at `../plugins` the
same way an external app would.

It has its own `pyproject.toml` and its own virtual environment, and runs
against the kitebase checkout of the workspace, editable: `uv run` uses the
library as it is on disk, with no extra step. The path is relative
(`../../server`), so it holds wherever the workspace is cloned; outside it,
point the source in `pyproject.toml` at a tag of the kitebase repository.

```bash
cd demo
uv sync                          # .venv, and kitebase in it
uv run kite.py                   # generates model.py, creates the DB, smoke test
uv run kitebase run website-css  # the CSS of the site, with the tailwindcss program
uv run server_flask.py           # or server_fastapi.py — http://localhost:8301
```

At the root is the public site of an invented company, and the admin under
`/admin/`, as an installation would have them. The site is made of the data of the
admin: the products marked "On the site", the documents of the container `site`
tagged Downloads, and a contact form whose requests wait in the CRM to be read.
What the demo adds for it is in `demo/plugins/demo_site`, its pages in `demo/site`.
The link from the site to the admin is there only because it is a demo.

Dev credentials: `admin` / `admin`.

Its admin client is the generic shell, built from a `kitebase-ui` checkout,
which is told where this app is and needs to know nothing else:

```bash
pnpm build:app /path/to/commons/demo                              # localhost:8301/admin/
KITEBASE_APP_ROOT=/path/to/commons/demo pnpm --filter shell dev   # localhost:5301
```

`demo/scripts/` plays the programs around the application: a supplier it asks, a shop
that calls it with a key, a service that sends a signed webhook. Copy
`secrets.example/` into `secrets/` first; what each one shows is in the README of
[gateway](plugins/gateway/README.md#trying-it).

## The documents app

`documents/` is the `dms` plugin used on its own, as an office that wants its
documents in order and nothing else yet: three shared plugins (`acl` and `dms`,
with `common`, `users` and `tags` they depend on) and a menu. It shows the
explorer, the notes, and who sees what: three containers, one open, one given
to Anna, one to Ben, and Clara who sees only the open one.

```bash
cd documents
uv sync
uv run kite.py                   # model.py, the DB, the users and a small archive
uv run server_fastapi.py         # or server_flask.py — http://localhost:8302
KITEBASE_APP_ROOT=/path/to/commons/documents pnpm --filter shell dev   # localhost:5302
```

Dev credentials: `admin` / `admin`, and `anna`, `ben`, `clara`, each with the
user name as password. The archive is a folder, `media/dms`: delete `media/`
with the database to start again.

Two inbound folders show how documents arrive: `media/inbound/scans`, into
General, and `media/inbound/invoices`, straight to Accounts as invoices. The
seed leaves three scans there; Collect now on the document list (Anna, or the
administrator) takes them, and so does `uv run kite.py collect`, the line a
crontab runs. What has no type waits in the To classify view.

## License

MIT — see [LICENSE](LICENSE).
