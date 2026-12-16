# dms

An archive of documents that stay ordinary files: files, notes and links in readable
folders, each with a small text beside it, the envelope, that says what it is. The database
is an index of them, made again from the disk when it is lost. The search looks inside the
documents too: PDFs, notes, office files.

**[What it is for, and how one works with it](help/en/about.md)** is the text the users find
in the guide of the application. This page is for who installs it.

It works alone, as the [documents app](../../documents) shows, or with the other plugins,
and then the documents of a customer or of a project are on their page. It can be read from
outside too: [website](../website/README.md) shows documents and pictures on its pages, and
[blog](../blog/README.md) publishes notes as posts.

It has no OCR, no versions of a document, no mail that comes in on its own, and it is not a
legal archive.

## Installing it

Include the plugin and give it a media root named `dms`:

```yaml
plugins:
  - path: ../commons/plugins
    include: [common, users, tags, acl, dms]

media:
  roots:
    dms: { type: fs, path: media/dms }

# Optional, the first two are the defaults
dms:
  max_size: 100MB
  accept: [pdf, jpg, png, docx, xlsx, odt, txt, md, ...]   # see store.py
  proposed_tags: [to-pay, Customers, Year/2026]
  views:
    - { id: invoices, label: Invoices, filter: { type: invoice }, group_by: [container_id] }
```

An application of the documents alone is `common`, `users`, `tags` and
`dms`; `acl` turns on the roles below.

The application also declares `pypdf` among its Python dependencies: it reads
the text of the PDFs for the search box. Without it the PDFs are found by
title, fields and tags only, and the rebuild says so.

**Back up the disk and the database together.** Without the database no
document is lost: `dms_reindex` rebuilds the index from the envelopes. What
the database alone holds are the links from records to documents. The index of the words, `dms-index/` beside
`config.yaml`, needs no backup: the rebuild makes it again.

## On disk

One folder per container under the root, with its manifest:

```
accounts/.container.yaml              label, restricted
accounts/2026/11/invoice.pdf          a file
accounts/2026/11/invoice.pdf.meta.yaml  its envelope
accounts/2026/11/meeting.md          a note: the envelope is its front matter
accounts/2026/11/riverside-site.meta.yaml a link: the envelope alone
accounts/.trash/<uuid>/               what was deleted
```

```yaml
# invoice.pdf.meta.yaml
uuid: 7f3c...
kind: file
title: Invoice 123 Riverside
original_name: scan0001.pdf
sha256: 9ac1...
type: invoice
tags: [to-pay, Customers/Riverside]
fields: { number: "123", date: 2026-10-14 }
```

The `uuid` is the identity of a document, and never changes. The row of a
document is trusted only as far as the disk confirms it: before anything
opens, moves or changes a file, the envelope at the row's path must carry the
row's uuid, or the answer is "not found, run the rebuild". Only the system
writes in the containers; a file put there by hand is reported by the
rebuild, as is a file changed from outside, an envelope with no file, or a
note with no front matter. The rebuild reports, and repairs nothing.

`disk.py` is the format alone and imports nothing of kitebase.

## Tags and views

A tag is a path, `Customers/Riverside/Contracts`, written in the envelope as
the user typed it, cleaned. The tables hold the vocabulary (`DocumentTag`,
with the plugin `tags`) and the links, aligned from the envelope after each
write and by the rebuild. A tag filters as its subtree: *has any of
Customers* takes Customers/Riverside too. A tag no document carries goes,
unless it is in `proposed_tags`, which are offered first while typing. A name
that cannot be a tag (`a//b`, a comma) is refused on a write and reported by
the rebuild, the envelope left as it is.

A view is a filter on the columns of `Document`, with an optional grouping on
some of them, one level per column. Views on the records the documents are
linked to come with the links.

`dms_tree` gives the explorer one level at a time, each node with its count
and the filter that lists its documents; `dms_tags` the tags offered while
typing.

## Searching the text

The search box of a list of documents finds the words inside them too: the
text of PDFs, office files (docx, xlsx, pptx, odt), emails, plain text and
notes. Every word typed must be there, as the start of a word: "inv north"
finds "Invoice, Northwind Trading". Accents do not count.

The text is read once, when a document comes in and by the rebuild, which
reads again only a file that changed. It is kept in an SQLite file of its own,
`dms-index/text.sqlite` beside the application's `config.yaml`, with SQLite's
full-text index (FTS5), whatever the database of the application:

- it is derived: deleting it loses nothing, and `dms_reindex` fills it again;
- it stays with the application and never in the `dms` root, which may be a
  network share, where SQLite's locks cannot be trusted;
- it knows no permission: it proposes documents to the search
  (`register_search_source` of kitebase), and the query that lists them applies
  the user's roles as always.

A scanned PDF has no text to read: recognising it (OCR) is still to come.

## The explorer

The page `dms_explorer` has the tree on the left (component `dms.tree`), the
documents it chooses in the middle and the card of the one under the cursor on
the right. The tree tells the page `filter` with the node's filter, which the
list takes as `$trigger.filter`; the container chosen above the tree narrows
both. The list creates files, notes and links through dialogs, and classifies
the ticked documents: a type, tags added and taken away, at most 200 at a time.

The card is a form with no model: it reads the envelope (`dms_card`) and saves
it (`dms_card_save`) with the digest it read. Its tags use the widget of a
RefSet, so they are the keys of `DocumentTag` with the new names beside them;
the envelope gets names. A file opens in a tab only when the browser runs
nothing in it (PDF, raster images), and is saved otherwise; a link only if it
is http, https or mailto.

A note opens in its own page (`dms_note`, component `dms.note`). Read shows the
text rendered by the server, with no raw HTML; Write edits the body only, with
the editor of the Markdown fields, while the frontmatter stays the card's. Its
button Markdown shows the text as it is on disk, to be written as plain text; a
note the formatted editor would lose a part of, as one with HTML, is written that
way only. That editor normalizes markdown as it
writes it back, so a note is saved only when its text was changed, and a note changed since it was read is refused, not
overwritten. New note asks for the container and the title, then opens the
page.

A note names a picture as any markdown does, by the path of the file from the note,
so it reads the same in any editor: `![The spine](spine.jpg "In 1931")` for one
beside it, `../11/spine.jpg` for one of another month. The button Picture offers the
images of the container, and no other container's is shown. A note moved to another
container leaves its pictures where they are.

## Who sees what

- `dms.user` sees, adds, changes and deletes the documents of the open
  containers, and of the containers they are a reader of.
- `dms.manager` also creates containers, always open, runs the rebuild and
  decides who sees a container (`dms.share`).
- A container is given to some users from the list of containers (Who sees
  it): their names go in its manifest, `readers: [anna, ben]`, and only they
  see it, its documents, its tags and its counts. With no readers it is open
  again. Whoever shares reaches only the containers they see, so a reserved
  container is passed on by its readers or by the administrator.
- The manifest is the source: the rebuild reads the readers back, and a name
  no user has is reported and still reserves the container, so a misspelling
  opens nothing.
- With many people, an installation may reserve a container to a role of its
  own instead: `restricted: true` in the manifest, written by the sysadmin, and
  the role in its policy plugin (the example is in `acl.yaml`). A container
  without a valid manifest is restricted.
- A tag is seen where a document that carries it is seen, or when proposed:
  the name of a tag of a restricted container does not leave it. The counts of
  the tree are the documents the user sees.
- The tables are written only by the plugin (`generic_writes: false`): `db`, a
  form or an import refuse them, the administrator too.

## Text files

A text file (txt, csv, md, json, xml, log, yaml) opens in a page of its own
and is written there in place, in a plain editor: nothing is reformatted. It
is written back as the bytes it was, in the same encoding (UTF-8, or the
Windows one) and with the same line endings, since the program that reads it
again expects them; a character the encoding cannot hold is refused. The save
sends the digest read, as a note's does, so a file changed meanwhile is
refused. The card and the fascicolo offer both ways, the page and the
download. The preview in the card shows the beginning of a text file, and the
text of a note as it is read. A file over 2 MB is
downloaded rather than edited.

## The documents of a record

A document is linked to the records it concerns: a contract to its partner,
an invoice to its supplier, one document to several records. The link lives in
the database (`DocumentLink`), never in the envelope: the envelope says what the
document is, the link who it is for. It names the document by its uuid, so a
rebuild of the documents from the disk finds the links again; the rebuild
reports a link whose document or record is gone, and removes none.

A table takes documents when it says so, with one key:

```yaml
tables:
  Partner:
    dms.links:
      upload_to: customers                 # where a file uploaded from a partner goes
      roles: [contract, invoice, quote]    # what the role is offered as, free text otherwise
```

`dms.links: {}` is enough to link. A table may also name the foreign keys its
documents reach, `follow: [partner_id]`: a document linked to an opportunity is
then linked to its partner too, with the same role, and further up when that
table follows in turn. Each is a link of its own, taken away on its own.

Its form then shows the fascicolo in a tab, and its lists may count the
documents:

```yaml
pages:
  partner_form:
    content:
      layout:
        - id: relations
          pages:
            - id: documents_tab
              label: Documents
              layout:
                - type: plugin
                  component: dms.record
```

The count is a virtual column whose expression is `links.count(cls, 'Partner')`
(see `dms_partners/model.py`). It counts what the user sees, the same number as
the tab; sorting or filtering a long list by it computes it for every row.

`dms_partners` does all of this for `Partner`: one table that nearly every
application has, where the answer is obvious. A plugin of several tables, like
crm or projects, is lit by the application, which chooses which tables take
documents and what they reach; the `upload_to` and the roles are always the
application's, since a container is named by whoever installs. The commons demo
shows the choices, in `demo/plugins/demo_documents`: an opportunity whose
documents reach the customer, a project that keeps the documents of its job,
a task whose documents reach the project and the customer, a campaign left out
on purpose.

Who sees what:

- The record is read with the user's permissions; its documents are those the
  user sees: through `Document.read` for whoever uses the documents, the open
  containers for whoever does not, a salesperson who works on the partners
  only. A restricted container stays its own, so two people may see two
  fascicoli of the same record, and two counts.
- Whoever may change the record links and unlinks the documents they see.
  Unlinking leaves the document where it is.
- A file uploaded from the record goes to a container the user chooses, by the
  rules of the documents, or to `upload_to`, as the system's write once the
  record is writable: whoever works on the partners files a document there
  without using the explorer.
- From the card of a document, the tab Linked to shows the records the user
  reads, and Link to... offers the tables that take documents.
- A document to link, and a record to link a document to, are chosen from a
  list on the stack, with its search and filters, then only the role is asked.
  Linking again says so, and what the role is now.
- Beside a list, the fascicolo of the row clicked is a plugin component like
  any other, `dms.record` with `props: {model: Partner}`: the demo puts it in a
  tab of the panel that already shows the activities.
- A title in the fascicolo opens the card of the document on the stack, as
  beside the list of the documents; the icon at the end of the row opens the
  file or the note. Whoever does not use the documents has no card: the title
  opens the file.
- A list may also open the fascicolo of its row on a page of its own, with a
  command that calls `dms_record_open` (scope `row`): `dms_partners` declares it
  on the lists of the partners.

## A field as a column

The fields of a type live in the envelopes, which no list sorts by. A plugin that needs
one adds a column to `Document` that names it, and it is kept like the rest of the row,
from the envelope, and by the rebuild:

```yaml
tables:
  Document:
    columns:
      - { name: published, type: Date, dms.field: published, editable: false }
```

On `Container` the same names a key of its manifest, which `store.mark_container` writes.

## Endpoints

| Endpoint | What it does |
|---|---|
| `dms_container_create` | a new open container: `id`, `label` |
| `dms_container_readers`, `dms_container_readers_set` | the dialog of who sees a container (`id`), and its `readers` written: user names, none to open it |
| `dms_upload` | a file, through the upload route: `container`, `file`, `title`, `type` |
| `dms_note_create`, `dms_link_create` | a note (`title`, `body`) or a link (`title`, `url`: http, https, mailto) |
| `dms_get` | one document: the row, its envelope, the `digest` of the envelope, a signed URL, the body of a note |
| `dms_update` | changes the envelope: title, type, tags, fields, url; `expect` is the digest read, and a change made since answers 409 |
| `dms_note_write` | the body of a note |
| `dms_text`, `dms_text_write` | a text file for its page (`uuid`): the text, its encoding, the digest; and the text written back (`body`, `expect`) |
| `dms_move`, `dms_trash` | to another container, to the trash |
| `dms_reindex` | aligns the tables with the disk, and says what does not add up |
| `dms_note_pictures` | the images that can go in a note, `uuid`, the last first; `words` looks in the titles |
| `dms_tree` | one level of the explorer: `source: tags` and a `node` (a path), or `source: views`, a `view` and the `path` of values chosen in it; `container` narrows it |
| `dms_tags` | the tags offered while typing `text` |
| `dms_containers` | the containers the user reads, for the choice above the tree |
| `dms_new`, `dms_container_new` | the dialog of a new document (`kind`: file, note, link) or container, then its creation |
| `dms_note` | a note for its page (`uuid`): the body, rendered too, and the digest |
| `dms_card`, `dms_card_save` | one document as its card shows it (`id` or `uuid`), and the card saved |
| `dms_classify`, `dms_classify_apply` | the dialog that classifies the ticked documents (`ids`), and the classification |
| `dms_record` | the fascicolo of a record (`model`, `id`): its documents the user sees, and what the user may do there |
| `dms_record_link`, `dms_record_unlink` | link the document `uuid` (or the row `document_id`) to the record, with a `role`, or take it out |
| `dms_record_upload` | a file from the record, through the upload route: into `container`, or the table's `upload_to`, then linked |
| `dms_record_new`, `dms_record_pick`, `dms_record_role` | the fascicolo's steps: the dialog of a file to upload; the list a document that exists is picked from; the role of the one picked |
| `dms_record_open` | the command of a list: the fascicolo of its row (`table`, `id`) as a page on the stack |
| `dms_document_links`, `dms_link_to` | the records a document (`uuid`) is linked to, and the dialog that links it to one |
| `dms_link_targets` | the tables that take documents, with their roles |

The lists are the `Document` and `Container` tables, read through `query`
like any table, with the roles above. The pages `dms_explorer`,
`dms_documents` and `dms_containers` show them; the application puts them in
its menu.
