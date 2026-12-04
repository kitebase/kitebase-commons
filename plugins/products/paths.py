"""The path of names of a category, kept on every write.

`full_name` is "Paper / Coated": what a combobox shows and a search matches.
It is computed when a category is written by any port, a seed or an import
included, which is why it lives on the session and not in a rule of the
table: before each flush, a new category gets its path, and one renamed or
moved gives the new path to its whole branch, in the same transaction.
"""
from sqlalchemy import event, inspect
from sqlalchemy.orm import Session

import kitebase.utils

SEPARATOR = ' / '


def _category_class():
    app = kitebase.utils.get_app()
    return (getattr(app, 'models', None) or {}).get('ProductCategory') if app else None


def path_of(session, node, Category) -> str:
    """The names from the root down to `node`. A loop already in the data
    stops the walk instead of running it forever."""
    names, seen = [], set()
    while node is not None and id(node) not in seen:
        seen.add(id(node))
        names.append(node.name or '')
        node = session.get(Category, node.parent_id) if node.parent_id is not None else None
    return SEPARATOR.join(reversed(names))


def _moved(node) -> bool:
    state = inspect(node)
    return any(state.attrs[name].history.has_changes() for name in ('name', 'parent_id'))


@event.listens_for(Session, 'before_flush')
def keep_paths(session, flush_context, instances):
    Category = _category_class()
    if Category is None:
        return
    touched = [o for o in session.new if isinstance(o, Category)]
    touched += [o for o in session.dirty if isinstance(o, Category) and _moved(o)]
    if not touched:
        return
    with session.no_autoflush:
        todo = list(touched)
        done = set()
        while todo:
            node = todo.pop()
            if id(node) in done:
                continue
            done.add(id(node))
            node.full_name = path_of(session, node, Category)
            if node.id is not None:
                todo.extend(session.query(Category).filter(Category.parent_id == node.id))
