"""The words inside the documents, in a SQLite file of their own.

A derived index, rebuilt from the disk by the reindex: losing it loses
nothing. It lives with the application, never in the dms root, because the
root may be a network share where SQLite's locks cannot be trusted; and it is
SQLite whatever the application's database is, so the search reads the same
on every engine. Like disk.py it imports nothing of kitebase.

One row per document, by uuid: the stamp of what was read (the content's
digest and the reader's version, so a changed file or a better reader is
read again) and the text. FTS5 indexes the text by words: a search goes to
the words, never through the rows.

What the user types becomes words that must all appear, each as the start of
a word: "fatt ross" finds "Fattura Rossi". Accents are ignored both ways.
The prefixes of two and three letters have an index of their own, a quarter
more on disk, without which "ra" reads every word starting with it.

Measured on 50,000 documents of 2,000 words each (a file of about 1.2 GB): a
rare word in under a millisecond, where a LIKE over the same text takes
two thirds of a second; a word in every document, ranked and cut to LIMIT, in
about a third of a second.
"""
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, List, Optional, Set

# The shape of the file, written in it (PRAGMA user_version). A file of
# another shape, an older tokenizer or other prefixes, is thrown away and made
# again empty: the reindex fills it. Raised with every change to _SCHEMA.
SCHEMA_VERSION = 1

# The documents a search proposes, best first: the keys travel to the main
# query as parameters, and the record rules decide there what the user sees.
LIMIT = 5000

_SCHEMA = """
CREATE TABLE IF NOT EXISTS texts (uuid TEXT PRIMARY KEY, stamp TEXT NOT NULL, body TEXT NOT NULL);
CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(
    body, content='texts', content_rowid='rowid', tokenize='unicode61 remove_diacritics 2',
    prefix='2 3');
CREATE TRIGGER IF NOT EXISTS texts_ai AFTER INSERT ON texts BEGIN
    INSERT INTO words(rowid, body) VALUES (new.rowid, new.body);
END;
CREATE TRIGGER IF NOT EXISTS texts_ad AFTER DELETE ON texts BEGIN
    INSERT INTO words(words, rowid, body) VALUES ('delete', old.rowid, old.body);
END;
CREATE TRIGGER IF NOT EXISTS texts_au AFTER UPDATE ON texts BEGIN
    INSERT INTO words(words, rowid, body) VALUES ('delete', old.rowid, old.body);
    INSERT INTO words(rowid, body) VALUES (new.rowid, new.body);
END;
"""


def query_of(text: str) -> Optional[str]:
    """What the user typed as an FTS5 query: every word, as a prefix. None
    when there is no word in it."""
    words = re.findall(r'\w+', text or '')
    return ' '.join(f'"{w}"*' for w in words) or None


class TextIndex:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = self._open()
        try:
            with db:
                yield db
        finally:
            db.close()

    def _open(self) -> sqlite3.Connection:
        """A connection on a file of this SCHEMA_VERSION: created when new,
        thrown away and created again when of another shape."""
        db = sqlite3.connect(self.path, timeout=10)
        version = db.execute('PRAGMA user_version').fetchone()[0]
        if version == SCHEMA_VERSION:
            return db
        if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'texts'").fetchone():
            db.close()
            self.discard()
            db = sqlite3.connect(self.path, timeout=10)
        db.execute('PRAGMA journal_mode=WAL')
        db.executescript(_SCHEMA)
        db.execute(f'PRAGMA user_version = {SCHEMA_VERSION}')
        return db

    def discard(self) -> None:
        """Remove the file, with what WAL keeps beside it."""
        for suffix in ('', '-wal', '-shm'):
            Path(f'{self.path}{suffix}').unlink(missing_ok=True)

    def stamp(self, uuid: str) -> Optional[str]:
        with self._db() as db:
            row = db.execute('SELECT stamp FROM texts WHERE uuid = ?', (uuid,)).fetchone()
        return row[0] if row else None

    def stamps(self) -> dict:
        """Every document of the index, with its stamp: what the reindex compares."""
        with self._db() as db:
            return dict(db.execute('SELECT uuid, stamp FROM texts'))

    def put(self, uuid: str, stamp: str, body: str) -> None:
        with self._db() as db:
            db.execute('INSERT INTO texts(uuid, stamp, body) VALUES (?, ?, ?) '
                       'ON CONFLICT(uuid) DO UPDATE SET stamp = excluded.stamp, '
                       'body = excluded.body', (uuid, stamp, body))

    def drop(self, uuids: Set[str]) -> None:
        with self._db() as db:
            db.executemany('DELETE FROM texts WHERE uuid = ?', [(u,) for u in uuids])

    def match(self, text: str, limit: int = LIMIT) -> List[str]:
        """The uuids of the documents holding every word typed, best first."""
        query = query_of(text)
        if query is None or not self.path.exists():
            return []
        with self._db() as db:
            rows = db.execute(
                'SELECT texts.uuid FROM words JOIN texts ON texts.rowid = words.rowid '
                'WHERE words MATCH ? ORDER BY rank LIMIT ?', (query, limit))
            return [r[0] for r in rows]
