"""The Python half of the `Authored` mixin: an author is never taken from a caller.

The columns fill themselves (`$user_id`, in model.yaml), but a default gives way
to a value, and any caller of an endpoint can send one. So while somebody is
signed in, what the session is told about the authors is undone before it is
written, whichever port it came through. With nobody signed in (a seed, an
import of old records) the code says who, or leaves it empty.

SQL text and bulk updates do not pass through the session, nor through here.
"""
from sqlalchemy import event, inspect as sa_inspect
from sqlalchemy.orm import Session

from kitebase.defaults import user_id

AUTHORS = ('created_by_id', 'updated_by_id')


class Authored:
    """What the tables with the mixin inherit from, and are recognised by."""


@event.listens_for(Session, 'before_flush')
def _authors_are_not_told(session, flush_context, instances) -> None:
    me = user_id()
    if me is None:
        return
    for obj in session.new:
        if isinstance(obj, Authored):
            for name in AUTHORS:
                setattr(obj, name, me)
    for obj in list(session.dirty):
        if isinstance(obj, Authored):
            told = [n for n in AUTHORS if sa_inspect(obj).attrs[n].history.has_changes()]
            if told:
                # Forgotten, not set: `onupdate` writes who changes the row, and a
                # row with no other change is not written at all
                session.expire(obj, told)
