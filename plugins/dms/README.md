# dms

Documents across the filesystem: files, notes and links, each with an
envelope on disk that says what it is. The disk is the source; the tables are
an index of it, rebuilt by `dms_reindex`.

This is the first slice: containers, documents, the writes and the rebuild.
Tags, views and the explorer come next.

## Installing it

Include the plugin and give it a media root named `dms`:

```yaml
plugins:
  - path: ../commons/plugins
    include: [common, users, acl, dms]

media:
  roots:
    dms: { type: fs, path: media/dms }

# Optional, these are the defaults
dms:
  max_size: 100MB
  accept: [pdf, jpg, png, docx, xlsx, odt, txt, md, ...]   # see store.py
```

An application of the documents alone is `common`, `users` and `dms`; `acl`
turns on the roles below.

**Back up the disk and the database together.** Without the database no
document is lost: `dms_reindex` rebuilds the index from the envelopes. What
the database alone holds will be the links from records to documents, which
come with a later slice.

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

The `uuid` is the identity of a document, and never changes. Only the system
writes in the containers; a file put there by hand is reported by the
rebuild, as is a file changed from outside, an envelope with no file, or a
note with no front matter. The rebuild reports, and repairs nothing.

`disk.py` is the format alone and imports nothing of kitebase.

## Who sees what

- `dms.user` sees, adds, changes and deletes the documents of the open
  containers.
- `dms.manager` also creates containers, always open, and runs the rebuild.
- A container is restricted only by its manifest, written by the sysadmin
  (`restricted: true`); a container without a valid manifest is restricted.
  The installation gives it a role of its own: the example is in `acl.yaml`.

## Endpoints

| Endpoint | What it does |
|---|---|
| `dms_container_create` | a new open container: `id`, `label` |
| `dms_upload` | a file, through the upload route: `container`, `file`, `title`, `type` |
| `dms_note_create`, `dms_link_create` | a note (`title`, `body`) or a link (`title`, `url`: http, https, mailto) |
| `dms_get` | one document: the row, its envelope, the `digest` of the envelope, a signed URL, the body of a note |
| `dms_update` | changes the envelope: title, type, tags, fields, url; `expect` is the digest read, and a change made since answers 409 |
| `dms_note_write` | the body of a note |
| `dms_move`, `dms_trash` | to another container, to the trash |
| `dms_reindex` | aligns the tables with the disk, and says what does not add up |

The lists are the `Document` and `Container` tables, read through `query`
like any table, with the roles above. The pages `dms_documents` and
`dms_containers` show them; the application puts them in its menu.
