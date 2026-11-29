"""The documents counted on the lists of opportunities and projects, as each
user sees them: the expression is dms's own (links.count).

This module is a mixin of the generated model, which defines the tables.
"""
from sqlalchemy import select
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import object_session

from dms import links


def _read(row, name):
    session = object_session(row)
    if session is None or row.id is None:
        return None
    cls = type(row)
    return session.scalar(select(getattr(cls, name)).where(cls.id == row.id))


class Opportunity:

    @hybrid_property
    def documents(self):
        return _read(self, 'documents')

    @documents.expression
    def documents(cls):
        return links.count(cls, 'Opportunity')


class Project:

    @hybrid_property
    def documents(self):
        return _read(self, 'documents')

    @documents.expression
    def documents(cls):
        return links.count(cls, 'Project')
