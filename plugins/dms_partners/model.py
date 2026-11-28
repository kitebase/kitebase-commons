"""The documents of a partner, counted in the query that loads a list.

This module is a mixin of the generated model, which defines the tables.
"""
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import object_session
from sqlalchemy import select

from dms import links


class Partner:

    @hybrid_property
    def documents(self):
        session = object_session(self)
        if session is None or self.id is None:
            return None
        cls = type(self)
        return session.scalar(select(cls.documents).where(cls.id == self.id))

    @documents.expression
    def documents(cls):
        return links.count(cls, 'Partner')
