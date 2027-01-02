"""`Authored`: who wrote a row and who changed it last, said by the server."""
import kitebase.context
import pytest
from kitebase.endpoint_db import handle_create, handle_delete, handle_update
from kitebase.errors import Invalid

ANN, BOB = {'id': 1, 'username': 'ann'}, {'id': 2, 'username': 'bob'}


def call(handler, app, user, **params):
    kitebase.context.replace(user)
    return handler(app, app.models['Page'], params, app.tables['Page'])


def create(app, user, **data):
    return call(handle_create, app, user, data={'title': 'One', **data})['data']['id']


def authors(app, key):
    with app.get_session() as s:
        page = s.get(app.models['Page'], key)
        return page.created_by_id, page.updated_by_id


def test_who_creates_it_and_who_changes_it_last(app):
    key = create(app, ANN)
    assert authors(app, key) == (1, 1)

    call(handle_update, app, BOB, id=key, data={'title': 'Two'})
    assert authors(app, key) == (1, 2)


def test_a_caller_does_not_choose_the_author(app):
    key = create(app, ANN, created_by_id=2, updated_by_id=2)
    assert authors(app, key) == (1, 1)

    call(handle_update, app, ANN, id=key, data={'title': 'Two', 'created_by_id': 2,
                                                'updated_by_id': 2})
    assert authors(app, key) == (1, 1)


def test_the_work_of_the_system_has_no_author(app):
    with app.get_session() as s:
        page = app.models['Page'](title='Seeded')
        s.add(page)
        s.commit()
        assert (page.created_by_id, page.updated_by_id) == (None, None)


def test_the_author_is_read_by_name(app):
    key = create(app, ANN)
    with app.get_session() as s:
        assert s.get(app.models['Page'], key).created_by.name == 'Ann'


def test_a_user_who_wrote_something_is_not_deleted(app):
    create(app, ANN)
    with pytest.raises(Invalid, match=r'Ann.*Page \(1\)'):
        handle_delete(app, app.models['User'], {'id': 1}, app.tables['User'])

    handle_delete(app, app.models['User'], {'id': 2}, app.tables['User'])
    with app.get_session() as s:
        assert [u.name for u in s.query(app.models['User'])] == ['Ann']


def test_naming_an_author_is_not_a_change(app):
    key = create(app, ANN)
    call(handle_update, app, BOB, id=key, data={'title': 'One', 'updated_by_id': 2})
    assert authors(app, key) == (1, 1)


def test_an_import_says_who_wrote_what_it_brings(app):
    with app.get_session() as s:
        page = app.models['Page'](title='Old', created_by_id=2, updated_by_id=1)
        s.add(page)
        s.commit()
        assert (page.created_by_id, page.updated_by_id) == (2, 1)


def test_a_change_of_the_system_has_no_author_unless_it_says_one(app):
    key = create(app, ANN)
    kitebase.context.replace({})
    for told, last in (({}, None), ({'updated_by_id': 2}, 2)):
        with app.get_session() as s:
            page = s.get(app.models['Page'], key)
            page.title = f'By {last}'
            for name, value in told.items():
                setattr(page, name, value)
            s.commit()
        assert authors(app, key) == (1, last)


def test_an_operation_may_write_a_row_and_leave_its_author(app):
    from users.model import authors_stay
    key = create(app, ANN)
    kitebase.context.replace(BOB)
    with app.get_session() as s:
        with authors_stay(s):
            s.get(app.models['Page'], key).title = 'Numbered'
            s.flush()
        s.commit()
    assert authors(app, key) == (1, 1)
