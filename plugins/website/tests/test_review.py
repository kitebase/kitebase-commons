"""
What is said of the texts of a page, and what is not.

What has to hold: only `<main>` is read, as it is drawn; a limit is changed or turned off
by the site and by the page, and a wrong one is said without stopping; the words of the
key phrase are found in any order and with another ending, and not in another word.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from website.review import limits, read, review, same_word, says         # noqa: E402

LONG = 'One ' + 'word ' * 39 + 'end.'


def html(main='', title='Garden tools', description='Tools for a garden'):
    return (f'<html><head><title>{title}</title><meta name="description" content="{description}"></head>'
            f'<body><nav>Menu</nav><main>{main}</main><footer><p>Footer</p></footer></body></html>')


def rules(main='', said=(), keyphrase=None, **head):
    return {a.rule: a.text for a in review('', html(main, **head), tuple(said), keyphrase)}


def test_only_the_main_part_is_read_and_as_blocks():
    text = read(html('<h1>Garden &amp; tools</h1><div>Loose <b>text</b>, here<p>First.</p><ul><li>One</li></ul></div>'
                     '<svg><title>Icon</title></svg><form><label>Name</label></form><p>Last<br>line</p>'))
    assert text.title == 'Garden tools' and text.heading == 'Garden & tools'
    assert text.paragraphs == ['Loose text, here', 'First.', 'One', 'Last line']


def test_a_good_page_has_nothing_to_say():
    assert rules('<h1>Garden tools</h1><p>We make the tools of a garden by hand.</p>', keyphrase='garden tool') == {}


def test_what_a_search_would_cut():
    said = rules(title='t' * 66, description='d' * 161)
    assert said['title'].startswith('66 ') and said['description'].startswith('161 ')


def test_long_sentences_and_paragraphs_are_counted_with_the_longest():
    said = rules(f'<p>Short. {LONG} {LONG}</p><p>{"Few words here. " * 41}</p>')
    assert said['sentence'].startswith('2 over 30 words, the longest of 41')
    assert said['paragraph'].startswith('1 over 120 words, the longest of 123')


def test_the_words_with_no_heading_between_them():
    text = '<p>Ten words.</p>' * 151
    assert "302 words with no heading, after 'Two'" == rules(f'<h1>One</h1><p>a</p><h2>Two</h2>{text}')['section']
    assert 'section' not in rules(f'{text[:-17]}<h2>Two</h2>{text[:-17]}')


def test_a_page_with_little_text_is_said_only_when_asked():
    assert rules('<p>Little.</p>') == {}
    assert rules('<p>Little.</p>', [{'words': True}]) == {'words': '1 words, less than 100'}


def test_pictures_without_an_alternative_text():
    said = rules('<img src="/a/b.png?w=3" alt=""><img src="c.png"><img src="d.png" alt="A rake"><img alt="">')
    assert said == {'images': 'no alternative text: b.png, c.png'}
    assert rules('<img src="https://example.org/480/720">')['images'].endswith(': https://example.org/480/720')


def test_the_limits_of_the_site_and_of_the_page_over_them():
    body = f'<p>{LONG}</p>'
    assert 'sentence' in rules(body)
    assert rules(body, [{'sentence': False}]) == {}
    assert rules(body, [{'sentence': 50}]) == {}
    assert 'sentence' in rules(body, [{'sentence': False}, {'sentence': 20}])
    assert 'sentence' in rules(body, [{'sentence': False}, {'sentence': True}])
    assert review('', html(body), (None, False)) == []


@pytest.mark.parametrize('said', [{'sentences': 3}, {'sentence': 'x'}, {'sentence': 0}, {'images': 3}, 'no'])
def test_a_wrong_limit_is_said_and_stops_nothing(said):
    found, wrong = limits(said)
    assert len(wrong) == 1 and found == limits()[0]
    assert 'review' in rules(said=[said])


@pytest.mark.parametrize('a, b, same', [
    ('gestionale', 'gestionali', True), ('gioco', 'giochi', True), ('company', 'companies', True),
    ('tool', 'tools', True), ('book', 'boot', False), ('gestionale', 'gestione', False), ('art', 'article', False)])
def test_two_forms_of_a_word(a, b, same):
    assert same_word(a, b) is same


def test_a_phrase_is_its_words_in_any_order():
    assert says("A Forlì, l'officina per le bici", 'officine di Forli')
    assert not says('Le bici di Forlì', 'officine di Forlì')
    assert says('An AI', 'ai')


def test_where_the_key_phrase_is_missing():
    body = '<h1>Welcome</h1><p>New</p><p>Everything somebody needs is here.</p><p>{}</p>'
    said = rules(body.format('Tools for every garden.'), keyphrase='garden tools', description='All')
    assert said == {'keyphrase': "'garden tools' is not in the description, main heading, first paragraph"}
    # The words of two sentences are not the phrase
    said = rules(body.format('A garden. Some tools.'), keyphrase='garden tools')
    assert said == {'keyphrase': "'garden tools' is not in the main heading, text"}
    assert rules(body, [{'keyphrase': False}], 'garden tools') == {}
