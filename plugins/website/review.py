"""
What it would be good to look at again in the pages of a site: facts that can be
counted, never a score. `kitebase run website-review` says them (export.py, which
draws the pages); nothing here stops anything.

A page is read as it is drawn, so a text that comes from the database counts like one
written in the YAML, and only what is inside `<main>`: the menu and the footer are the
same everywhere. The pages kept out of the search engines are not read.

`review:` in site.yaml changes the limits, or turns one off with `false`; a page says
its own over them, or `review: false` to be left alone:

    review: {sentence: 25, paragraph: false}

`keyphrase:` on a page is what somebody would type to find it. Its words have to be
together, in any order, in the title, the description, the main heading and the first
paragraph. How often it is repeated is not counted: a text written to repeat it reads
badly. Whether anybody searches for it, only a search engine knows.

Nothing depends on the language: no list of words, and two forms of a word are the
same when only their ending differs (`same_word`).
"""
import re
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Tuple

# What is too much, or too little for `words`. The first two are about what the results of
# a search show before cutting it; the others are a habit of who writes, to be tuned.
LIMITS: Dict[str, int] = {
    'title': 65,            # characters
    'description': 160,     # characters
    'words': 100,           # in the whole page, at least; only when asked for
    'section': 300,         # words with no heading between them
    'paragraph': 120,       # words
    'sentence': 30,         # words
}
SWITCHES = ('images', 'keyphrase')      # on or off, with nothing to measure
# Off until `true` or a number: a list, a product, an address are short and fine.
ASKED = ('words',)

HEADINGS = {'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}
BLOCKS = HEADINGS | {
    'address', 'article', 'aside', 'blockquote', 'dd', 'details', 'div', 'dl', 'dt', 'figcaption', 'figure',
    'header', 'hr', 'li', 'main', 'ol', 'p', 'section', 'summary', 'table', 'td', 'th', 'tr', 'ul'}
# Not a text of the page: what is drawn, what is run, what is filled in.
SILENT = {'button', 'form', 'nav', 'noscript', 'script', 'style', 'svg', 'template'}
WORD = re.compile(r"\w+")
SENTENCE = re.compile(r'(?<=[.!?])\s+(?=\W*[^\W\d_a-z])')
# What a word may change at its end and stay itself: libro libri, gioco giochi, company companies.
ENDING = re.compile(r'h?[aeiouy]{0,2}[nsx]?')
LEAD = 5        # the words that make a paragraph of a line, for the first one


@dataclass
class Advice:
    page: str           # its name, '' for the first one
    rule: str           # a key of LIMITS or SWITCHES, or 'review'
    text: str


@dataclass
class Text:
    """What a page says: its head, and the blocks of `<main>` in order."""
    title: str = ''
    description: str = ''
    blocks: List[Tuple[str, str]] = field(default_factory=list)     # (h1..h6 or '', text)
    images: List[str] = field(default_factory=list)                 # the ones with no alternative text

    @property
    def paragraphs(self) -> List[str]:
        return [text for tag, text in self.blocks if not tag]

    @property
    def heading(self) -> str:
        return next((text for tag, text in self.blocks if tag == 'h1'), '')


class _Reader(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.text = Text()
        self.inside = False         # <main>
        self.silent: List[str] = []
        self.heading = ''
        self.titled = False
        self.said: List[str] = []

    def flush(self) -> None:
        text = ' '.join(''.join(self.said).split())
        self.said = []
        if text:
            self.text.blocks.append((self.heading, text))

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        said = dict(attrs)
        if tag == 'title' and not self.inside:
            self.titled = not self.text.title
        elif tag == 'meta' and said.get('name') == 'description':
            self.text.description = said.get('content') or ''
        elif tag == 'main':
            self.inside = True
        if not self.inside:
            return
        if tag in SILENT:
            self.silent.append(tag)
        elif self.silent:
            return
        elif tag == 'img':
            # With no address it is a frame a script fills
            if said.get('src') and not (said.get('alt') or '').strip():
                # Of another site the last part may say nothing (.../480/720)
                address = str(said['src']).split('?')[0]
                self.text.images.append(address if '://' in address else address.rsplit('/', 1)[-1])
        elif tag == 'br':
            self.said.append(' ')
        elif tag in BLOCKS:
            self.flush()
            if tag in HEADINGS:
                self.heading = tag

    def handle_endtag(self, tag: str) -> None:
        if tag == 'title':
            self.titled = False
        if not self.inside:
            return
        if self.silent:
            if tag == self.silent[-1]:
                self.silent.pop()
        elif tag in BLOCKS:
            self.flush()
            if tag in HEADINGS:
                self.heading = ''
            self.inside = tag != 'main'

    def handle_data(self, data: str) -> None:
        if self.titled:
            self.text.title += data
        elif self.inside and not self.silent:
            self.said.append(data)


def read(html: str) -> Text:
    reader = _Reader()
    reader.feed(html)
    reader.close()
    return reader.text


# ── Words ────────────────────────────────────────────────────────────────────

def words(text: str) -> List[str]:
    """The words of a text, without case and accents."""
    plain = unicodedata.normalize('NFD', text.casefold())
    return WORD.findall(''.join(c for c in plain if not unicodedata.combining(c)))


def same_word(a: str, b: str) -> bool:
    if a == b:
        return True
    common = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return common >= 3 and all(ENDING.fullmatch(w[common:]) for w in (a, b))


def says(text: str, phrase: str) -> bool:
    """Whether every word of the phrase is in the text; the ones of one or two letters
    (di, a, of) are not asked for, unless there is nothing else."""
    wanted = words(phrase)
    wanted = [w for w in wanted if len(w) > 2] or wanted
    found = set(words(text))
    return all(any(same_word(w, f) for f in found) for w in wanted)


# ── The review ───────────────────────────────────────────────────────────────

def limits(*said: Any) -> Tuple[Dict[str, Any], List[str]]:
    """The limits, with what site.yaml and the page say over them, and what is wrong in it."""
    found: Dict[str, Any] = {**LIMITS, **{name: True for name in SWITCHES},
                             **{name: False for name in ASKED}}
    wrong = []
    for one in said:
        if one is None or one is True:
            continue
        if not isinstance(one, dict):
            wrong.append(f'false, or a mapping of {", ".join(found)}, not {one!r}')
            continue
        for key, value in one.items():
            if key not in found:
                wrong.append(f'{key}: not one of {", ".join(found)}')
            elif isinstance(value, bool):
                found[key] = LIMITS.get(key, True) if value else False
            elif key in LIMITS and isinstance(value, int) and value > 0:
                found[key] = value
            else:
                wrong.append(f'{key}: {"a number, or " if key in LIMITS else ""}true or false, not {value!r}')
    return found, wrong


def review(page: str, html: str, said: Tuple[Any, ...] = (), keyphrase: Any = None) -> List[Advice]:
    """The advice on a page; `said` are the `review:` of the site and of the page."""
    if any(one is False for one in said):
        return []
    most, wrong = limits(*said)
    found = [Advice(page, 'review', text) for text in wrong]
    text = read(html)

    def say(rule: str, what: str) -> None:
        found.append(Advice(page, rule, what))

    for rule, value in (('title', text.title), ('description', text.description)):
        if most[rule] and len(value) > most[rule]:
            say(rule, f'{len(value)} characters, a search shows about {most[rule]}')
    total = sum(len(words(t)) for _, t in text.blocks)
    if most['words'] and total < most['words']:
        say('words', f"{total} words, less than {most['words']}")
    if most['section']:
        heading, count = '', 0
        for tag, block in [*text.blocks, ('h1', '')]:
            if not tag:
                count += len(words(block))
                continue
            if count > most['section']:
                say('section', f"{count} words with no heading, after {_start(heading) if heading else 'the start'}")
            heading, count = block, 0
    sentences = [s for p in text.paragraphs for s in SENTENCE.split(p)]
    for rule, all_of in (('paragraph', text.paragraphs), ('sentence', sentences)):
        long = [t for t in all_of if len(words(t)) > most[rule]] if most[rule] else []
        if long:
            top = max(long, key=lambda t: len(words(t)))
            say(rule, f"{len(long)} over {most[rule]} words, the longest of {len(words(top))}: {_start(top)}")
    if most['images'] and text.images:
        names = list(dict.fromkeys(text.images))
        say('images', f"no alternative text: {', '.join(names[:5])}"
                      + (f' and {len(names) - 5} more' if len(names) > 5 else ''))
    if most['keyphrase'] and keyphrase:
        phrase = str(keyphrase)
        first = next((p for p in text.paragraphs if len(words(p)) >= LEAD), '')
        places = [('title', text.title), ('description', text.description), ('main heading', text.heading)]
        # In the text it is enough that one sentence says it, and best that it is at the start
        places.append(('first paragraph', first) if any(says(s, phrase) for s in sentences)
                      else ('text', ''))
        missing = [name for name, where in places if not says(where, phrase)]
        if missing:
            say('keyphrase', f"'{phrase}' is not in the {', '.join(missing)}")
    return found


def _start(text: str) -> str:
    return f"'{text if len(text) <= 60 else text[:57].rstrip() + '...'}'"


def told(advice: List[Advice]) -> str:
    """The advice page by page, for a terminal."""
    lines: List[str] = []
    page: Optional[str] = None
    for one in advice:
        if one.page != page:
            page = one.page
            lines.append(f'/{page}')
        lines.append(f'  {one.rule}: {one.text}')
    return '\n'.join(lines)
