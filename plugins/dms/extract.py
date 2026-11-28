"""The text inside a file, for the search box: a derived, rebuildable thing.

Like disk.py this module imports nothing of kitebase. It reads what a
digital document already holds as text: a generated PDF, an office file, an
email, plain text. A scan has no text to read, and gives an empty string: the
OCR is another step, with a program of its own.

`text_of()` answers in three ways, and the difference matters to the index:

    a string     the text, possibly empty: read, and nothing more to find
    None         not read now, worth trying again later (a reader missing,
                 such as pypdf not installed)

Nothing here raises on a bad file: a PDF that does not open is a document
with no text, not a failed upload.
"""
import email
import email.policy
import re
import zipfile
from pathlib import Path
from typing import Iterable, List, Optional
from xml.etree import ElementTree

# Raised when the way of reading text changes, so that a reindex reads every
# file again instead of keeping what an older reader found.
VERSION = '1'

# The text kept for one document. A search finds a document by its words, and
# a million characters is several hundred pages of text.
MAX_CHARS = 1_000_000

# How much of one part of a zip an office file may unpack: a document.xml is
# rarely more than a few megabytes, a zip bomb is.
MAX_PART = 20 * 1024 * 1024

PLAIN = ('txt', 'md', 'csv', 'xml', 'json')


def readers_missing() -> List[str]:
    """The readers that are not installed, by package name: the documents
    they read get no text until they are."""
    try:
        import pypdf  # noqa: F401
    except ImportError:
        return ['pypdf']
    return []


def text_of(path: Path, name: Optional[str] = None) -> Optional[str]:
    """The text of the file at `path`; `name`, the name it came with, gives
    the kind when the stored name lost it."""
    ext = (name or path.name).rsplit('.', 1)[-1].lower() if '.' in (name or path.name) else ''
    try:
        if ext == 'pdf':
            return _pdf(path)
        if ext in ('docx', 'xlsx', 'pptx'):
            return _ooxml(path, ext)
        if ext in ('odt', 'ods', 'odp'):
            return _zip_xml(path, ['content.xml'], _ODF_BREAKS)
        if ext == 'eml':
            return _eml(path)
        if ext in PLAIN:
            return clean(_decode(path.read_bytes()[:MAX_CHARS * 4]))
    except Exception:
        # A damaged or hostile file: no text, and the document stays as it is
        return ''
    return ''


def clean(text: str) -> str:
    """Text as the index keeps it: spaces folded, empty lines gone, bounded."""
    text = re.sub(r'[ \t\r\f\v]+', ' ', text)
    text = re.sub(r' ?\n\s*', '\n', text)
    return text.strip()[:MAX_CHARS]


def _decode(data: bytes) -> str:
    for encoding in ('utf-8', 'cp1252'):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            pass
    return data.decode('latin-1')


def _pdf(path: Path) -> Optional[str]:
    try:
        from pypdf import PdfReader
    except ImportError:
        return None
    reader = PdfReader(str(path))
    if reader.is_encrypted and not reader.decrypt(''):
        return ''
    parts, size = [], 0
    for page in reader.pages:
        text = page.extract_text() or ''
        parts.append(text)
        size += len(text)
        if size >= MAX_CHARS:
            break
    return clean('\n'.join(parts))


# The elements after which a line ends, and those that stand for a space, by
# local name; the text of the skipped ones is not the document's (field codes)
_OOXML_BREAKS = {'p', 'br', 'si', 'row'}
_ODF_BREAKS = {'p', 'h', 'line-break', 'table-row'}
_SPACES = {'tab', 's', 'tc', 'table-cell'}
_SKIPPED = {'instrText', 'rPh', 'annotation'}


def _ooxml(path: Path, ext: str) -> str:
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
    if ext == 'docx':
        wanted = ['word/document.xml'] + sorted(
            n for n in names if re.match(r'word/(header|footer|footnotes|endnotes)\d*\.xml$', n))
    elif ext == 'xlsx':
        wanted = ['xl/sharedStrings.xml']
    else:
        wanted = sorted((n for n in names if re.match(r'ppt/slides/slide\d+\.xml$', n)),
                        key=lambda n: int(re.search(r'(\d+)\.xml$', n).group(1)))
    return _zip_xml(path, wanted, _OOXML_BREAKS)


def _zip_xml(path: Path, members: Iterable[str], breaks: set) -> str:
    out: List[str] = []
    with zipfile.ZipFile(path) as z:
        present = set(z.namelist())
        for member in members:
            if member not in present or z.getinfo(member).file_size > MAX_PART:
                continue
            with z.open(member) as f:
                _xml_text(f, breaks, out)
    return clean(''.join(out))


def _xml_text(stream, breaks: set, out: List[str]) -> None:
    _walk(ElementTree.parse(stream).getroot(), breaks, out)


def _walk(element, breaks: set, out: List[str]) -> None:
    local = element.tag.rsplit('}', 1)[-1]
    if local in _SKIPPED:
        return
    if element.text:
        out.append(element.text)
    for child in element:
        _walk(child, breaks, out)
        if child.tail:
            out.append(child.tail)
    if local in breaks:
        out.append('\n')
    elif local in _SPACES:
        out.append(' ')


def _eml(path: Path) -> str:
    with open(path, 'rb') as f:
        message = email.message_from_binary_file(f, policy=email.policy.default)
    head = [str(message.get(h) or '') for h in ('subject', 'from', 'to', 'cc')]
    body = message.get_body(preferencelist=('plain', 'html'))
    text = body.get_content() if body is not None else ''
    if body is not None and body.get_content_type() == 'text/html':
        text = re.sub(r'<[^>]+>', ' ', text)
    names = [part.get_filename() or '' for part in message.iter_attachments()]
    return clean('\n'.join(head + [text] + names))
