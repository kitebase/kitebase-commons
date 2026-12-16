"""The blog through the dispatcher.

What has to hold: a reader gets what is out and nothing else, neither a draft, nor a
post of a day to come, nor a document; publishing says the day and the address, which
stays when the title changes and belongs to one post; a draft keeps its address; the
selection keeps its order and drops what is not out; a cover is a picture of the
same container; the index is rebuilt from the disk alone. With more than one blog each has
its posts and its addresses, and a container that is not one gives nothing.

    (cd commons/demo && uv run pytest -q ../plugins/blog/tests)
"""
import datetime

import pytest

from kitebase import apptime
from kitebase.endpoints import CommandDispatcher
from kitebase.media import UploadedFile

PNG = (b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00'
       b'\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99=\x1d'
       b'\x00\x00\x00\x00IEND\xaeB`\x82')


def call(operation, parameters, roles=('dms.manager',)):
    return CommandDispatcher().send({
        'operation': operation, 'parameters': parameters,
        'context': {'id': 1, 'username': 'ada', 'roles': list(roles), 'is_admin': False}})


def ok(operation, parameters, roles=('dms.manager',)):
    reply = call(operation, parameters, roles)
    assert reply['status'] == 'success', reply.get('message')
    return reply['data']


def read(**params):
    return ok('blog_posts', params, ['reader'])['records']


def day(n):
    return (apptime.today() + datetime.timedelta(days=n)).isoformat()


@pytest.fixture
def write(app):
    """Write a post, published when a day is given; its row id."""
    ok('blog_new', {'kind': 'note'})

    def make(title, published=None, body='Some words.', tags=(), container='blog', **said):
        uuid = ok('dms_note_create', {'container': container, 'title': title, 'body': body,
                                      'tags': list(tags)})['uuid']
        with app.get_session() as s:
            row = s.query(app.models['Document']).filter_by(uuid=uuid).one().id
        if published or said:
            ok('blog_publish_apply', {'id': row, 'published': published, **said})
        return row
    return make


def test_a_reader_gets_what_is_out_the_last_first(write):
    write('Draft')
    write('Tomorrow', day(1))
    write('Old', day(-9))
    write('Today', day(0))
    assert [p['title'] for p in read()] == ['Today', 'Old']
    for slug, found in (('today', 1), ('tomorrow', 0), ('draft', 0), ('nothing', 0)):
        assert len(ok('blog_post', {'slug': slug}, ['reader'])) == found


def test_a_reader_has_the_posts_and_not_the_documents(write):
    row = write('Today', day(0))
    assert call('blog_posts', {}, [])['code'] == 403
    assert call('dms_documents', {'container': 'blog'}, ['reader'])['code'] == 403
    assert call('blog_publish', {'id': row}, ['reader'])['code'] == 403


def test_the_dialog_proposes_the_day_the_address_and_the_writer(write):
    step = ok('blog_publish', {'id': write("Perché l'inchiostro blu?")})
    assert step['values']['published'] == day(0)
    assert step['values']['slug'] == 'perche-l-inchiostro-blu'
    assert step['values']['author'] == 'Ada'


def test_the_address_stays_when_the_title_changes(app, write):
    row = write('First title', day(0))
    with app.get_session() as s:
        uuid = s.get(app.models['Document'], row).uuid
    ok('dms_update', {'uuid': uuid, 'changes': {'title': 'Second title'}})
    post, = read()
    assert (post['title'], post['slug']) == ('Second title', 'first-title')
    assert ok('blog_publish', {'id': row})['values']['slug'] == 'first-title'


def test_the_card_of_the_document_keeps_what_the_blog_wrote(write):
    row = write('With a card', day(0), summary='Short.')
    values = ok('dms_card', {'id': row})
    values['fields'] = {**values['fields'], 'published': day(0)}      # a date comes back as text
    ok('dms_card_save', {'data': {**values, 'title': 'Another'}})
    post, = read()
    assert (post['title'], post['slug'], post['summary']) == ('Another', 'with-a-card', 'Short.')


def test_an_address_is_of_one_post_and_well_written(write):
    write('One', day(0))
    row = write('Two')
    taken = call('blog_publish_apply', {'id': row, 'published': day(0), 'slug': 'one'})
    assert taken['status'] == 'error' and 'One' in taken['message']
    assert call('blog_publish_apply', {'id': row, 'slug': 'Two Words'})['status'] == 'error'


def test_without_a_day_it_is_a_draft_again_with_its_address(write):
    row = write('Second thoughts', day(0), slug='thoughts')
    ok('blog_publish_apply', {'id': row, 'published': None, 'slug': 'thoughts'})
    assert read() == []
    assert ok('blog_publish', {'id': row})['values']['slug'] == 'thoughts'


def test_by_tag_by_number_and_by_choice(write):
    for n, tag in ((1, 'Paper/Cotton'), (2, 'Ink'), (3, 'Paper')):
        write(f'Post {n}', day(-n), tags=[tag])
    assert [p['slug'] for p in read(tag='Paper')] == ['post-1', 'post-3']
    assert read(tag='Nothing') == []
    assert [p['slug'] for p in read(last=2)] == ['post-1', 'post-2']
    write('Draft')
    assert [p['slug'] for p in read(posts=['post-3', 'draft', 'post-1'])] == ['post-3', 'post-1']
    turned = ok('blog_posts', {'offset': 2, 'limit': 2}, ['reader'])
    assert [p['slug'] for p in turned['records']] == ['post-3'] and turned['total'] == 3


def tags(**params):
    return ok('blog_tags', params, ['reader'])


def test_the_categories_are_the_tags_of_what_is_out(write):
    write('One', day(-1), tags=['Paper/Cotton', 'Ink'])
    write('Two', day(-2), tags=['Paper'])
    write('Draft', tags=['Secret'])
    write('Later', day(1), tags=['Secret too'])
    assert tags(blog='blog')[0]['blog'] == 'blog'
    assert [{k: v for k, v in t.items() if k != 'blog'} for t in tags()] == [
        {'slug': 'paper-cotton', 'tag': 'Paper/Cotton', 'label': 'Cotton', 'posts': 1},
        {'slug': 'ink', 'tag': 'Ink', 'label': 'Ink', 'posts': 1},
        {'slug': 'paper', 'tag': 'Paper', 'label': 'Paper', 'posts': 2}]
    assert [t['slug'] for t in tags(post='two')] == ['paper']
    assert [t['tag'] for t in tags(slug='paper-cotton')] == ['Paper/Cotton']
    assert tags(slug='secret') == [] and tags(post='draft') == []
    assert call('blog_tags', {}, [])['code'] == 403


def test_a_tag_goes_by_its_address_too(write):
    write('One', day(-1), tags=['Paper/Cotton'])
    write('Two', day(-2), tags=['Paper'])
    assert [p['slug'] for p in read(tag='paper-cotton')] == ['one']
    assert [p['slug'] for p in read(tag='paper')] == ['one', 'two']


def test_related_posts_share_a_tag_the_closest_first(write):
    write('This', day(-1), tags=['Paper', 'Ink'])
    write('One in common', day(-2), tags=['Paper'])
    write('Two in common', day(-3), tags=['Paper', 'Ink'])
    write('None', day(-4), tags=['Pens'])
    write('Draft', tags=['Paper', 'Ink'])
    assert [p['slug'] for p in read(related='this')] == ['two-in-common', 'one-in-common']
    assert [p['slug'] for p in read(related='this', last=1)] == ['two-in-common']
    assert read(related='none') == [] and read(related='nothing') == []


def test_a_cover_is_a_picture_of_the_blog(write):
    picture = ok('dms_upload', {'container': 'blog', 'file': UploadedFile('desk.png', iter([PNG]))})
    row = write('With a cover', day(0))
    choices = [f for f in ok('blog_publish', {'id': row})['view']['layout'][0]['fields']
               if f['name'] == 'cover'][0]['choices']
    assert [c['value'] for c in choices] == [picture['uuid']]
    ok('blog_publish_apply', {'id': row, 'published': day(0), 'cover': picture['uuid'],
                              'summary': 'A desk.'})
    post, = read(variants={'small': 'medium'})
    assert post['cover'] and post['small'] and post['cover'] != post['small']
    assert post['summary'] == 'A desk.'
    assert call('blog_publish_apply', {'id': row, 'cover': 'nobody'})['status'] == 'error'


def test_the_pictures_of_the_text_come_with_their_address(two):
    ok('dms_upload', {'container': 'blog', 'file': UploadedFile('desk.png', iter([PNG]))})
    ok('dms_upload', {'container': 'plain', 'file': UploadedFile('plan.png', iter([PNG]))})
    month = apptime.today().strftime('%Y/%m')
    two('Shown', day(0), body=f'![A desk](desk.png "Ours")\n\n![Plan](../../../plain/{month}/plan.png)')
    body = ok('blog_post', {'blog': 'blog', 'slug': 'shown', 'variants': {'body': 'medium'}},
              ['reader'])[0]['body']
    assert f'![A desk](media/dms/blog/{month}/desk.png?v=medium&' in body and '"Ours")' in body
    assert 'media/dms/plain' not in body


def test_a_post_without_a_cover_says_none(write):
    write('Bare', day(0))
    assert read()[0]['cover'] is None


def test_the_text_comes_with_the_post_and_not_with_the_list(write):
    write('Long', day(0), body='# Words\n\nMany.')
    assert 'Many.' in ok('blog_post', {'slug': 'long'}, ['reader'])[0]['body']
    assert 'body' not in read()[0]


def test_the_index_comes_back_from_the_disk(app, write):
    write('Kept', day(-1), slug='kept-here')
    before = read()
    with app.get_session() as s:
        s.query(app.models['Document']).delete()
        s.commit()
    assert read() == []
    ok('dms_reindex', {})
    assert read() == before


def test_a_post_written_by_hand_may_say_the_day_alone(app):
    from dms import store
    ok('blog_new', {'kind': 'note'})
    note = store.disk_of(app).root / 'blog' / 'by-hand.md'
    note.write_text('---\nuuid: 7b0c1a52-0f0e-4b57-9b1e-1f0f4c3d2a11\nkind: note\ntitle: By hand\n'
                    f'fields:\n  published: {day(-1)}\n---\nWords.\n', encoding='utf-8')
    ok('dms_reindex', {})
    assert read()[0]['slug'] == 'by-hand'
    assert len(ok('blog_post', {'slug': 'by-hand'}, ['reader'])) == 1


def test_only_a_note_of_the_blog_is_published(app):
    ok('dms_container_create', {'id': 'other', 'label': 'Other'})
    ok('dms_note_create', {'container': 'other', 'title': 'Elsewhere'})
    with app.get_session() as s:
        row = s.query(app.models['Document']).one().id
    assert call('blog_publish', {'id': row})['status'] == 'error'


def test_the_container_is_made_by_who_may(app):
    assert 'ask who manages' in call('blog_new', {'kind': 'note'}, ['dms.user'])['message']
    assert ok('blog_new', {'kind': 'note'})['then']['params']['container'] == 'blog'
    assert ok('blog_new', {'kind': 'file'}, ['dms.user'])['values']['container'] == 'blog'


@pytest.fixture
def two(app, write):
    """A second blog, `sport`, and a container that is not one."""
    for code in ('sport', 'plain'):
        ok('dms_container_create', {'id': code, 'label': code.title()})
    ok('blog_container', {'id': 'sport', 'blog': True})
    return write


def test_before_the_first_post_a_page_shows_nothing(app):
    assert read(blog='blog') == [] and tags(blog='blog') == []


def test_each_blog_has_its_posts_and_without_one_they_are_together(two):
    two('Goal', day(-1), container='sport')
    two('Ink', day(-2))
    assert [p['slug'] for p in read(blog='sport')] == ['goal']
    assert [(p['blog'], p['blog_label'], p['slug']) for p in read()] == \
        [('sport', 'Sport', 'goal'), ('blog', 'Blog', 'ink')]
    assert call('blog_posts', {'blog': 'plain'}, ['reader'])['code'] == 400


def test_an_address_is_of_one_post_in_its_blog(two):
    two('Holidays', day(0), container='sport')
    two('Holidays', day(-1))
    assert ok('blog_post', {'blog': 'blog', 'slug': 'holidays'}, ['reader'])[0]['blog'] == 'blog'
    assert call('blog_post', {'slug': 'holidays'}, ['reader'])['code'] == 400
    assert [p['blog'] for p in read(posts=['blog/holidays', 'sport/holidays'])] == ['blog', 'sport']


def test_a_note_elsewhere_is_never_a_post_whatever_it_says(app, two):
    ok('dms_note_create', {'container': 'plain', 'title': 'Salaries',
                           'fields': {'published': day(-1), 'slug': 'salaries'}})
    assert read() == []


def test_a_container_stops_being_a_blog_and_comes_back(two):
    two('Goal', day(-1), container='sport')
    ok('blog_container', {'id': 'sport', 'blog': False})
    assert read() == []
    ok('blog_container', {'id': 'sport', 'blog': True})
    ok('dms_reindex', {})
    assert len(read()) == 1


def test_only_who_shares_containers_says_which_is_a_blog(two):
    assert call('blog_container', {'id': 'plain', 'blog': True}, ['dms.user'])['code'] == 403


def test_with_more_than_one_the_dialog_asks_which(two):
    step = ok('blog_new', {'kind': 'note'})
    assert 'container' not in step['then']['params'] and not step['values'].get('container')
    field = [f for f in step['view']['layout'][0]['fields'] if f['name'] == 'container'][0]
    assert [c['value'] for c in field['choices']] == ['blog', 'sport']
    files = ok('blog_new', {'kind': 'file'})
    assert files['values']['container'] is None
