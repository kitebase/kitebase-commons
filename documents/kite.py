"""documents harness: loads the app, generates model.py, fills an empty archive.

Run from this directory:  uv run kite.py
Its commands, through the kitebase CLI:  kitebase check, kitebase db-check, ...
"""
import kitebase
import kitebase.context
import kitebase.utils


def setup(generate: bool = True):
    """Load plugins, compute schema, (re)generate model.py."""
    app = kitebase.utils.get_app().declare("config.yaml")
    if generate:
        print("Generated model.py" if app.generate() else "model.py up to date.")
    return app, app.plugins


# ── The seed ──────────────────────────────────────────────────────────────────
#
# Development data, not a mechanism: users only while there are none, the
# archive only while the disk has no container. Everything is invented. The
# password of each user is its user name.

USERS = [
    # username, name, roles
    ("admin", "Administrator", []),
    ("anna", "Anna Wells", ["dms.manager"]),
    ("ben", "Ben Carter", ["dms.user"]),
    ("clara", "Clara Moss", ["dms.user"]),
]

# code, label, readers: none is open to whoever uses the documents
CONTAINERS = [
    ("general", "General", []),
    ("accounts", "Accounts", ["anna"]),
    ("board", "Board", ["ben"]),
]

WELCOME = """# Welcome to the archive

This is the document archive of kitebase on its own. Every document lives in a
**container**, and a container is open to everyone or given to some users:

- **General** is open: everyone sees it.
- **Accounts** is seen by Anna only.
- **Board** is seen by Ben only.

Sign in as `anna`, `ben` or `clara` (the password is the user name) and the
tree on the left changes: the tags, the views and the counts are those of the
documents each one sees.

Tags are paths: *Suppliers/Riverside Hardware* is under *Suppliers*, and a
click on *Suppliers* shows both. Tick some documents and use **Classify** to
add or take away tags on all of them at once.
"""

HOURS = """# Office hours

| Day | Morning | Afternoon |
|---|---|---|
| Monday to Thursday | 8:30 - 12:30 | 14:00 - 17:30 |
| Friday | 8:30 - 12:30 | closed |

The office is closed on public holidays.
"""

VAT = """# VAT deadlines

- **16th of each month**: payment of the VAT of the month before.
- **End of the quarter**: the quarterly return.

Ask Anna before paying an invoice marked *to-pay*.
"""

MINUTES = """# Board meeting, 12 March 2026

Present: Ben Carter, the directors.

1. The budget for 2027 is approved as drafted.
2. The move to the new office is planned for the autumn.
3. Next meeting in June.
"""

# container, kind, title, type, tags, body or url or pdf lines, fields
DOCUMENTS = [
    ("general", "note", "Welcome to the archive", None, ["Guides"], WELCOME),
    ("general", "note", "Office hours", None, ["Guides"], HOURS),
    ("general", "file", "Fire safety plan", "procedure", ["Safety"],
     ["Fire safety plan", "Exits: main door and the back stairs.",
      "Meeting point: the car park."], {"owner": "Office manager", "reviewed": "2026-09-15"}),
    ("general", "link", "Kitebase on GitHub", None, ["Guides"],
     "https://github.com/kitebase/kitebase"),
    ("accounts", "file", "Invoice 2026-014 Riverside Hardware", "invoice",
     ["Suppliers/Riverside Hardware", "Year/2026", "to-pay"],
     ["Riverside Hardware Ltd", "Invoice 2026-014", "Shelving brackets, 40 pieces",
      "Total: 1,240.00"],
     {"number": "2026-014", "date": "2026-10-03", "supplier": "Riverside Hardware Ltd",
      "amount": "1240", "paid": False}),
    ("accounts", "file", "Invoice 2026-021 Northwind Trading", "invoice",
     ["Suppliers/Northwind Trading", "Year/2026"],
     ["Northwind Trading", "Invoice 2026-021", "Office paper, 20 boxes", "Total: 310.00"],
     {"number": "2026-021", "date": "2026-11-12", "supplier": "Northwind Trading",
      "amount": "310", "paid": True}),
    ("accounts", "note", "VAT deadlines", None, ["Taxes"], VAT),
    ("board", "note", "Board meeting, March 2026", "minutes", ["Meetings/2026"], MINUTES,
     {"meeting": "2026-03-12", "body": "Board"}),
    ("board", "file", "Budget 2027", None, ["Year/2027"],
     ["Budget 2027", "Staff: 182,000", "Premises: 46,000", "Equipment: 21,500"]),
]


def pdf(lines):
    """A one-page PDF with these lines, the first as a heading: enough for a
    browser to open."""
    def text(value):
        return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    stream = ["BT", "/F1 20 Tf", "72 760 Td", f"({text(lines[0])}) Tj", "/F1 12 Tf"]
    for line in lines[1:]:
        stream += ["0 -24 Td", f"({text(line)}) Tj"]
    stream.append("ET")
    content = "\n".join(stream).encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1, xref)
    return bytes(out)


def seed(app, model):
    with app.get_session() as session:
        if not session.query(model.User).first():
            for username, name, roles in USERS:
                session.add(model.User(
                    name=name, username=username, password=username,
                    email=f"{username}@example.com", is_admin=username == "admin",
                    roles=roles))
            session.commit()
        admin = session.query(model.User).filter_by(username="admin").one()
        admin_id = admin.id

    from dms import store  # type: ignore
    if store.disk_of(app).containers():
        return
    # The archive is written through the plugin's own functions, which judge
    # each write with the rules of the user: here the administrator
    kitebase.context.replace({"id": admin_id, "username": "admin", "is_admin": True})
    try:
        seed_archive()
    finally:
        kitebase.context.replace({})


def seed_archive():
    from kitebase.media import UploadedFile
    from dms import store  # type: ignore

    # The rebuild fills the catalog of the types from `dms: types`, and marks
    # the tags of `dms: proposed_tags`, offered from the start
    store.reindex()
    for code, label, readers in CONTAINERS:
        store.create_container(code, label)
        if readers:
            store.set_readers(code, readers)
    for container, kind, title, kind_of, tags, content, *fields in DOCUMENTS:
        meta = {"type": kind_of, "tags": tags} if kind_of else {"tags": tags}
        if fields:
            meta["fields"] = fields[0]
        if kind == "note":
            store.add_note(container, title, content, meta)
        elif kind == "link":
            store.add_link(container, title, content, meta)
        else:
            name = title.lower().replace(" ", "-") + ".pdf"
            store.add_file(container, UploadedFile(name, iter([pdf(content)])),
                           dict(meta, title=title))
    seed_inbound(kitebase.utils.get_app())


# What the scanners left overnight: Collect now takes them
INBOUND = [
    ("scans", "scan-0001.pdf", ["Delivery note", "Riverside Hardware Ltd", "40 shelving brackets"]),
    ("scans", "scan-0002.pdf", ["Letter", "From the landlord", "The rent goes up in January"]),
    ("invoices", "invoice-2026-033.pdf", ["Northwind Trading", "Invoice 2026-033",
                                         "Printer toner, 6 cartridges", "Total: 420.00"]),
]


def seed_inbound(app):
    import os
    import time
    then = time.time() - 3600
    for root, name, lines in INBOUND:
        folder = app.media.roots[root].provider.base
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        path.write_bytes(pdf(lines))
        os.utime(path, (then, then))


def main():
    app, plugins = setup()

    import model  # type: ignore  # generated
    app.open(model)
    # The servers sign media URLs with their own key; the smoke run needs one too
    app.media.set_signing_key("smoke")
    seed(app, model)

    print(f"Plugins loaded: {', '.join(plugins.sorted)}")
    with app.get_session() as session:
        print(f"Documents: {session.query(model.Document).count()} in "
              f"{session.query(model.Container).count()} containers")
    print("documents smoke OK")


if __name__ == "__main__":
    from pathlib import Path

    from kitebase.cli import DB_COMMANDS, make_parser, run_cli

    parser = make_parser()
    parser.commands.add_parser(
        "collect", help="take the files waiting in the inbound folders (for a crontab)")
    args = parser.parse_args()

    if args.command == "collect":
        app, plugins = setup(generate=False)
        import model  # type: ignore  # generated

        app.open(model)
        # Nothing is served from here: a key only so the documents can be described
        app.media.set_signing_key("collect")
        from dms import inbound  # type: ignore
        result = inbound.collect()
        print(result["message"])
        if result.get("detail"):
            print(result["detail"])
    elif args.command in DB_COMMANDS:
        app, plugins = setup()
        import model  # type: ignore  # generated by setup()

        app.open(model, create_all=False, check_schema=False)
        run_cli(app, args, output_dir=Path("data"))
    elif args.command:
        app, _ = setup(generate=False)
        run_cli(app, args, output_dir=Path("data"))
    else:
        main()
