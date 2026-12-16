"""A date as a person reads it, in the language of the page: `{published|date}`.

The month by name, which no language reads the other way round. A language that is not
here gets the date as it is written in the data, 2026-12-16, which nobody mistakes.
"""
import datetime
from typing import Any

MONTHS = {
    'en': 'January February March April May June July August September October November December',
    'it': 'gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre',
    'de': 'Januar Februar März April Mai Juni Juli August September Oktober November Dezember',
    'fr': 'janvier février mars avril mai juin juillet août septembre octobre novembre décembre',
    'es': 'enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre',
}
SHAPES = {'de': '{day}. {month} {year}', 'es': '{day} de {month} de {year}'}


def readable(value: Any, lang: str) -> str:
    """`value`, a date, a moment or either in ISO form, as a text; None as nothing."""
    if value is None or value == '':
        return ''
    try:
        day = datetime.date.fromisoformat(str(value)[:10])
    except ValueError:
        return str(value)
    lang = str(lang or '').lower().replace('_', '-').split('-')[0]
    if lang not in MONTHS:
        return day.isoformat()
    return SHAPES.get(lang, '{day} {month} {year}').format(
        day=day.day, month=MONTHS[lang].split()[day.month - 1], year=day.year)
