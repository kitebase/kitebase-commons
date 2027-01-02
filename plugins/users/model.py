"""The Python half of the `Authored` mixin: who writes a row is never taken from a caller.

A new row takes its authors from the defaults of the columns (`$user_id`, in
model.yaml), but a default gives way to a value, and any caller of an endpoint
can send one. So while somebody is signed in, what the session is told about the
authors is undone before it is written, whichever port it came through. With
nobody signed in (a seed, an import of old records) the code says who, or leaves
it empty.

A change writes `updated_by_id` here and not through an `onupdate`, so that an
operation can write a row without becoming its author (`authors_stay`).

SQL text and bulk updates do not pass through the session, nor through here.
"""
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import event, inspect as sa_inspect
from sqlalchemy.orm import Session

from kitebase.defaults import user_id

AUTHORS = ('created_by_id', 'updated_by_id')
_STAY = 'users.authors_stay'


class Authored:
    """What the tables with the mixin inherit from, and are recognised by."""


@contextmanager
def authors_stay(session) -> Iterator[None]:
    """
    The rows flushed inside the block keep who changed them last: for an operation
    that writes on a row without changing what it says, as numbering it. Flush
    before leaving the block.
    """
    session.info[_STAY] = True
    try:
        yield
    finally:
        session.info.pop(_STAY, None)


@event.listens_for(Session, 'before_flush')
def _sign(session, flush_context, instances) -> None:
    me = user_id()
    for obj in session.new:
        if me is not None and isinstance(obj, Authored):
            for name in AUTHORS:
                setattr(obj, name, me)
    for obj in list(session.dirty):
        if not isinstance(obj, Authored):
            continue
        told = [n for n in AUTHORS if sa_inspect(obj).attrs[n].history.has_changes()]
        if me is not None and told:
            session.expire(obj, told)
        # What changed in its collections is theirs: the row answers for itself
        if session.info.get(_STAY) or not session.is_modified(obj, include_collections=False):
            continue
        if me is not None or 'updated_by_id' not in told:
            obj.updated_by_id = me
