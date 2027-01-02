"""The slides of a text in Markdown.

    ## The first            a slide
    - a point
                            a line `---` divides them
    Note: what to say       from here to the next slide, the speaker's

    ---

    Detail:                 alone at the top: a further look at the slide before
    ## More about it

The text is divided before it is Markdown: a `---` under a line of text would be a
heading, and a `Note:` under a list a piece of its last point, shown to everybody.
Inside a block of code neither means anything.
"""
import re
from typing import Any, Dict, List

from kitebase import access
from kitebase.endpoints import endpoint

FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})')
DIVIDER = re.compile(r'^-{3,}\s*$')
NOTE = re.compile(r'^Notes?:\s*', re.I)
DETAIL = re.compile(r'^Detail:\s*$', re.I)


def split(text: str) -> List[Dict[str, Any]]:
    """[{text, notes, detail}], the empty ones left out."""
    found: List[Dict[str, Any]] = []
    shown: List[str] = []
    notes: List[str] = []
    into, fence, detail = shown, '', False

    def close() -> None:
        slide = '\n'.join(shown).strip('\n')
        if slide.strip():
            found.append({'text': slide, 'notes': '\n'.join(notes).strip(), 'detail': detail})

    for line in (text or '').splitlines():
        mark = FENCE.match(line)
        if fence:
            if mark and mark.group(1).startswith(fence) and not line.strip(' `~'):
                fence = ''
        elif mark:
            fence = mark.group(1)
        elif DIVIDER.match(line):
            close()
            shown, notes, detail = [], [], False
            into = shown
            continue
        elif DETAIL.match(line) and not any(s.strip() for s in shown):
            detail = True
            continue
        elif into is shown and NOTE.match(line):
            into = notes
            line = NOTE.sub('', line)
        into.append(line)
    close()
    return found


@endpoint('webslides_split', access=access.AUTHENTICATED)
def webslides_split(params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The slides of the text it is given: it reads nothing, so whoever sees the page may."""
    return split(str(params.get('text') or ''))
