"""The vocabulary of a tagged table, and the resolver that turns names into tags.

A table whose vocabulary takes the `TagVocabulary` mixin accepts names in its
RefSet field: `[3, 7, "PEACH"]` links tags 3 and 7 and the tag named peach,
whatever its case, creating it when it does not exist yet.

A name may be a path, `Customers/Riverside`, and a tag filters as its subtree:
*has any of Customers* also takes Customers/Riverside. A name without `/` is a
path of one piece.
"""
from sqlalchemy import and_, event, or_, select
from sqlalchemy.orm import aliased

from kitebase import access
from kitebase.i18n import _
from kitebase.refsets import register_resolver
from kitebase.transforms import ValidationError

SEPARATOR = '/'


def _clean_piece(piece):
    return ' '.join(str(piece).split())


def _fold_piece(piece):
    return _clean_piece(str(piece).replace('_', ' ').replace('-', ' ')).casefold()


def _pieces(name):
    return str(name).split(SEPARATOR)


def clean_name(name):
    """The name as stored: in each piece, spaces trimmed at the ends and
    collapsed inside."""
    return SEPARATOR.join(_clean_piece(piece) for piece in _pieces(name))


def name_key(name):
    """The name as compared: case, `_` and `-` make no difference, piece by piece.

    Italian literature, italian_literature and Italian-literature are one tag,
    and so are Customers/Riverside and customers / riverside.
    """
    return SEPARATOR.join(_fold_piece(piece) for piece in _pieces(name))


def name_error(name):
    """Why a name cannot be a tag, or None.

    The comma separates tags wherever a list is written as text (the widget, an
    import): a tag holding one could be neither typed nor read back. A piece of
    a path cannot be empty: `a//b` and `/a` name no node.
    """
    if not _clean_piece(name):
        return _('A tag needs a name')
    if ',' in str(name):
        return _('A tag name cannot contain a comma')
    if not all(_fold_piece(piece) for piece in _pieces(name)):
        return _('A tag path cannot have an empty piece')
    return None


class TagVocabulary:
    """Mixin of a tag vocabulary: keeps `name` clean and `name_key` in step with it.

    The key of a node is a prefix of the keys of its subtree, the `/` kept: the
    subtree is a range on the indexed key, `key = 'a' OR (key > 'a/' AND key <
    'a0')`, on every engine. Intermediate nodes are not rows: Customers exists
    because Customers/Riverside does.
    """


@event.listens_for(TagVocabulary, 'before_insert', propagate=True)
@event.listens_for(TagVocabulary, 'before_update', propagate=True)
def _keep_the_key(mapper, connection, target):
    error = name_error(target.name or '')
    if error:
        raise ValidationError({'name': error})
    target.name = clean_name(target.name)
    target.name_key = name_key(target.name)


def subtree(target_class, keys):
    """The ids of the tags under the tags `keys`, themselves included: a SELECT."""
    node = aliased(target_class)
    under = or_(target_class.name_key == node.name_key,
                and_(target_class.name_key > node.name_key + SEPARATOR,
                     target_class.name_key < node.name_key + '0'))
    return select(target_class.id).join(node, under).where(node.id.in_(keys))


class TagNames:
    """Resolver of the RefSets whose target is a tag vocabulary (kitebase.refsets)."""

    creates = True      # a name the vocabulary lacks becomes a tag

    @staticmethod
    def applies_to(target_class):
        return issubclass(target_class, TagVocabulary)

    @staticmethod
    def expand(target_class, keys):
        """The keys a filter on `keys` stands for: their subtrees."""
        return subtree(target_class, keys)

    @staticmethod
    def resolve(session, target_class, ref, values):
        for value in values:
            if isinstance(value, str) and _clean_piece(value) and name_error(value):
                raise ValidationError({ref.name: name_error(value)})
        names = {name_key(v): v for v in values if isinstance(v, str) and _clean_piece(v)}
        found = {}
        if names:
            query = select(target_class).where(target_class.name_key.in_(list(names)))
            found = {tag.name_key: tag.id for tag in session.scalars(query)}

        missing = [key for key in names if key not in found]
        if missing and not access.can(f'{target_class.__name__}.create'):
            raise ValidationError({ref.name: _('You may not create new tags')})
        for key in missing:
            tag = target_class(name=names[key])
            session.add(tag)
            session.flush()
            found[key] = tag.id

        keys = []
        for value in values:
            if isinstance(value, str):
                if _clean_piece(value):
                    keys.append(found[name_key(value)])
            else:
                keys.append(value)
        return keys


register_resolver(TagNames)
