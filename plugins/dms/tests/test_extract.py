"""The text inside a file, and the index of its words.

Both modules are pure, like disk.py: what they read and how they find it is
tested here without an application. The text is derived, so the promises are
few and firm: a file that cannot be read gives no text and never an error,
a reader that is missing gives "try again later", and a search finds every
word typed as the start of a word, accents or not.
"""
import ast
import email.message
import importlib.util
import zipfile
from pathlib import Path

import pytest

from conftest import pdf

HERE = Path(__file__).resolve().parents[1]


def _load(name):
    """By path, as test_disk does: no application, no plugin package."""
    spec = importlib.util.spec_from_file_location(f'dms_{name}_under_test', HERE / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


extract = _load('extract')
textindex = _load('textindex')
TextIndex, query_of = textindex.TextIndex, textindex.query_of


@pytest.mark.parametrize('module', ['extract.py', 'textindex.py'])
def test_imports_nothing_of_kitebase(module):
    tree = ast.parse((HERE / module).read_text(encoding='utf-8'))
    names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    names += [n.module or '' for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    assert not [n for n in names if n.split('.')[0] == 'kitebase']


# ── Reading ───────────────────────────────────────────────────────────────────

def test_a_generated_pdf_gives_its_text(tmp_path):
    path = tmp_path / 'a.pdf'
    path.write_bytes(pdf(['Northwind Trading', 'Invoice 2026-033']))
    text = extract.text_of(path)
    assert 'Northwind Trading' in text and 'Invoice 2026-033' in text


def test_the_name_it_came_with_gives_the_kind(tmp_path):
    """The stored name may have lost the extension; the envelope keeps it."""
    path = tmp_path / 'scan'
    path.write_bytes(pdf(['Delivery note']))
    assert 'Delivery note' in extract.text_of(path, 'Scan 01.PDF')


def test_a_damaged_file_gives_no_text_and_no_error(tmp_path):
    for name, data in (('bad.pdf', b'%PDF-1.4 nothing here'), ('bad.docx', b'not a zip'),
                       ('bad.odt', b'PK\x03\x04garbage')):
        path = tmp_path / name
        path.write_bytes(data)
        assert extract.text_of(path) == ''


def test_a_missing_reader_says_try_again_later(tmp_path, monkeypatch):
    """None, not '': the index must not remember a PDF as having no text."""
    import builtins
    real = builtins.__import__

    def without_pypdf(name, *args, **kwargs):
        if name == 'pypdf':
            raise ImportError(name)
        return real(name, *args, **kwargs)
    monkeypatch.setattr(builtins, '__import__', without_pypdf)
    path = tmp_path / 'a.pdf'
    path.write_bytes(pdf(['x']))
    assert extract.text_of(path) is None
    assert extract.readers_missing() == ['pypdf']


def _zip(path, members):
    with zipfile.ZipFile(path, 'w') as z:
        for name, data in members.items():
            z.writestr(name, data)


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def test_a_docx_gives_its_paragraphs_and_not_its_field_codes(tmp_path):
    path = tmp_path / 'a.docx'
    _zip(path, {
        'word/document.xml': f'<w:document {W}><w:body>'
        '<w:p><w:r><w:t>Lease </w:t></w:r><w:r><w:t>agreement</w:t></w:r></w:p>'
        '<w:p><w:r><w:instrText>PAGE \\* MERGEFORMAT</w:instrText></w:r>'
        '<w:r><w:t>Riverside</w:t></w:r></w:p></w:body></w:document>',
        'word/footer1.xml': f'<w:ftr {W}><w:p><w:r><w:t>Page footer</w:t></w:r></w:p></w:ftr>'})
    text = extract.text_of(path)
    assert text.splitlines()[:2] == ['Lease agreement', 'Riverside']
    assert 'Page footer' in text and 'MERGEFORMAT' not in text


def test_an_odt_keeps_the_order_of_spans_and_text(tmp_path):
    path = tmp_path / 'a.odt'
    _zip(path, {'content.xml':
         '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
         'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><office:body><office:text>'
         '<text:h>Minutes</text:h><text:p>The <text:span>board</text:span> met<text:s/>on Monday</text:p>'
         '</office:text></office:body></office:document-content>'})
    assert extract.text_of(path) == 'Minutes\nThe board met on Monday'


def test_an_email_gives_its_head_its_body_and_its_attachments(tmp_path):
    message = email.message.EmailMessage()
    message['Subject'] = 'Quote for the shelves'
    message['From'] = 'ben@example.com'
    message['To'] = 'anna@example.com'
    message.set_content('Forty brackets, delivered on Friday.')
    message.add_attachment(b'x', maintype='application', subtype='pdf', filename='quote-77.pdf')
    path = tmp_path / 'a.eml'
    path.write_bytes(bytes(message))
    text = extract.text_of(path)
    for expected in ('Quote for the shelves', 'ben@example.com', 'Forty brackets', 'quote-77.pdf'):
        assert expected in text


def test_plain_text_in_utf8_or_in_the_windows_encoding(tmp_path):
    (tmp_path / 'a.txt').write_bytes('Città di Udine'.encode('utf-8'))
    (tmp_path / 'b.csv').write_bytes('Città;Udine'.encode('cp1252'))
    assert extract.text_of(tmp_path / 'a.txt') == 'Città di Udine'
    assert extract.text_of(tmp_path / 'b.csv') == 'Città;Udine'


def test_an_image_has_no_text_to_read(tmp_path):
    (tmp_path / 'a.jpg').write_bytes(b'\xff\xd8\xff')
    assert extract.text_of(tmp_path / 'a.jpg') == ''


def test_the_text_is_folded_and_bounded(monkeypatch):
    monkeypatch.setattr(extract, 'MAX_CHARS', 10)
    assert extract.clean('a  \t b\n\n\n  c') == 'a b\nc'
    assert len(extract.clean('x' * 50)) == 10


# ── The index ─────────────────────────────────────────────────────────────────

@pytest.fixture
def index(tmp_path):
    index = TextIndex(tmp_path / 'idx' / 'text.sqlite')
    index.put('u1', 's1', 'Fattura Rossi Mario, città di Udine')
    index.put('u2', 's2', 'Contratto di locazione, Rossi')
    index.put('u3', 's3', '')
    return index


def test_every_word_typed_as_the_start_of_a_word(index):
    assert set(index.match('rossi')) == {'u1', 'u2'}
    assert index.match('fatt ross') == ['u1']
    assert index.match('rossi verdi') == []
    assert index.match('ossi') == []


def test_accents_are_ignored_both_ways(index):
    assert index.match('citta') == ['u1']
    assert index.match('città') == ['u1']


def test_what_the_user_types_never_breaks_the_query(index):
    assert query_of('"rossi" OR (x') == '"rossi"* "OR"* "x"*'
    assert query_of(' -*: ') is None
    assert index.match('"rossi" AND') == []
    assert index.match('***') == []


def test_a_text_read_again_replaces_the_old_one(index):
    index.put('u1', 's1b', 'Fattura Bianchi')
    assert index.match('rossi') == ['u2']
    assert index.match('bianchi') == ['u1']
    assert index.stamps() == {'u1': 's1b', 'u2': 's2', 'u3': 's3'}


def test_a_document_dropped_is_found_no_more(index):
    index.drop({'u1', 'u3'})
    assert index.match('rossi') == ['u2']
    assert set(index.stamps()) == {'u2'}


def test_an_index_never_built_finds_nothing(tmp_path):
    assert TextIndex(tmp_path / 'none.sqlite').match('rossi') == []
    assert not (tmp_path / 'none.sqlite').exists()


def test_a_file_of_another_shape_is_made_again_empty(index, monkeypatch):
    """An older tokenizer or other prefixes: the index is derived, so the file
    is thrown away rather than migrated, and the reindex fills it again."""
    assert index.match('rossi')
    monkeypatch.setattr(textindex, 'SCHEMA_VERSION', textindex.SCHEMA_VERSION + 1)
    assert index.match('rossi') == [] and index.stamps() == {}
    index.put('u9', 's9', 'Rossi again')
    assert index.match('rossi') == ['u9']


def test_a_file_of_this_shape_is_kept(index):
    assert TextIndex(index.path).stamps() == {'u1': 's1', 'u2': 's2', 'u3': 's3'}
