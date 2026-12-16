"""A feed of a page, in RSS 2.0: what a reader of feeds asks to know what is new.

A page says what is in it, `feed: {from: <source>, item: {title, href, text, date}}`, the
item filled by each row as in any list; the file is `feed.xml` beside the page. A reader
of feeds has no page to start from: every address in it is whole, under the one the site
is published at (`website: url:`).
"""
import datetime
from email.utils import format_datetime
from typing import Any, Callable, Dict, List
from xml.etree import ElementTree as ET

FILE = 'feed.xml'
KEYS = ('title', 'href', 'text', 'date')
# How many rows a feed holds, unless it says `limit:`
LIMIT = 20
ATOM = 'http://www.w3.org/2005/Atom'


def moment(value: Any) -> str:
    """A date, a moment or either in ISO form, as RSS writes it; nothing for what is not one."""
    try:
        found = datetime.datetime.fromisoformat(str(value))
    except ValueError:
        return ''
    if found.tzinfo is None:
        found = found.replace(tzinfo=datetime.timezone.utc)
    return format_datetime(found)


def write(title: str, text: str, lang: str, page: str, items: List[Dict[str, Any]],
          absolute: Callable[[str], str]) -> str:
    """The feed of the page at `page`, an address of the site like the `href` of the items."""
    ET.register_namespace('atom', ATOM)
    rss = ET.Element('rss', version='2.0')
    channel = ET.SubElement(rss, 'channel')

    def say(parent: ET.Element, name: str, value: Any, **more: str) -> None:
        if value not in (None, ''):
            ET.SubElement(parent, name, more).text = str(value)

    say(channel, 'title', title)
    say(channel, 'link', absolute(page))
    # The one element of the channel that may not be left out, whatever it says
    say(channel, 'description', text or title)
    say(channel, 'language', lang)
    ET.SubElement(channel, f'{{{ATOM}}}link', href=absolute(f"{page.strip('/')}/{FILE}"),
                  rel='self', type='application/rss+xml')
    for item in items:
        entry = ET.SubElement(channel, 'item')
        say(entry, 'title', item.get('title'))
        if item.get('href'):
            address = absolute(str(item['href']))
            say(entry, 'link', address)
            say(entry, 'guid', address)
        say(entry, 'description', item.get('text'))
        say(entry, 'pubDate', moment(item['date']) if item.get('date') else None)
    ET.indent(rss)
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(rss, encoding='unicode') + '\n'
