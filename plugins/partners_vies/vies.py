"""
The name and the address of a partner, proposed from its VAT number.

A proposal of the form: it fills the draft and the person saves, after reading
it. What the form holds already is replaced only once the person says so.

VIES knows who trades across the borders of the Union, and not every VAT number
that is good inside its own country: a number it does not have is said to be not
there, never to be wrong.
"""
import re
from typing import Any, Dict, Optional, Tuple

from kitebase import access, settings
from kitebase.endpoints import endpoint
from kitebase.errors import Unavailable
from kitebase.flow import proposal
from kitebase.i18n import _, _f

from gateway.services import ask

# The countries as VIES writes them: Greece is EL, Northern Ireland XI
COUNTRIES = frozenset('AT BE BG CY CZ DE DK EE EL ES FI FR HR HU IE IT LT LU LV MT NL PL PT RO SE '
                      'SI SK XI'.split())
NOTHING = '---'

_ITALIAN_CITY = re.compile(r'(\d{5})\s+(.+?)\s+([A-Z]{2})')


def _code(value: Any) -> Optional[str]:
    """A country as VIES writes it, or None for one it does not have."""
    code = str(value or '').strip().upper()
    code = {'GR': 'EL'}.get(code, code)
    return code if code in COUNTRIES else None


def split_number(value: Any, country: Any = None) -> Tuple[Optional[str], str]:
    """The country and the number: the prefix wins, then the country given."""
    number = re.sub(r'[^A-Z0-9]', '', str(value or '').upper())
    prefix = _code(number[:2])
    return (prefix, number[2:]) if prefix else (_code(country), number)


def split_address(country: str, text: Any) -> Dict[str, Optional[str]]:
    """The lines VIES gives, as the columns of an address, all of them: the city
    of the address before does not stay beside the new street. Only the Italian
    form is taken apart; the others stay whole, on the line of the street."""
    lines = [' '.join(line.split()) for line in str(text or '').splitlines() if line.strip()]
    if lines in ([], [NOTHING]):
        return {}
    city = _ITALIAN_CITY.fullmatch(lines[-1]) if country == 'IT' else None
    if not city:
        return {'address': ', '.join(lines), 'zip': None, 'city': None, 'state': None}
    return {'address': ', '.join(lines[:-1]) or None, 'zip': city[1], 'city': city[2], 'state': city[3]}


def _own_country() -> Any:
    """The country of who runs the system, where the plugin `company` says it."""
    provider = settings.provider()
    return provider.get('company.country') if provider and provider.has('company.country') else None


@endpoint('partner_from_vat', access=access.PER_TABLE)
@proposal('Partner')
def partner_from_vat(ctx):
    """
    The name and the address of a partner, from the European register of the VAT
    numbers (VIES). The country is the prefix of the number, else the one of the
    partner, else that of the company.
    """
    country, number = split_number(ctx.record.get('vat_number'),
                                   _code(ctx.record.get('country')) or _own_country())
    if not number:
        ctx.stay(_('Write the VAT number first'))
    if not country:
        ctx.stay(_('Write the country before the VAT number, as in IT01234567890'))

    said = ask('vies_vat', country=country, number=number)
    if said['outcome'] not in ('VALID', 'INVALID', 'INVALID_INPUT'):
        raise Unavailable(_f('The register of {country} does not answer now: try again later',
                             country=country))
    if not said['valid']:
        ctx.stay(_f('VIES does not have {number}. It may be mistyped, or belong to someone '
                    'who does not trade with other countries of the Union',
                    number=f'{country}{number}'))

    found = split_address(country, said['address'])
    name = ' '.join(str(said['name'] or '').split())
    if name and name != NOTHING:
        found = {'name': name, **found}
    if not found:
        ctx.info(_f('{number} is valid, but its country does not give the name and the address',
                    number=f'{country}{number}'))
        return

    # A country written in another way, as Italy, is left to the person
    if not ctx.record.get('country') or _code(ctx.record['country']) not in (None, country):
        found['country'] = {'EL': 'GR'}.get(country, country)

    lost = [ctx.record[column] for column, value in found.items()
            if ctx.record.get(column) and ctx.record[column] != value]
    if lost and not ctx.confirm('partner_vies_replace', _f(
            'VIES has: {found}. Replace what the form has now ({lost})?',
            found=', '.join(value for value in found.values() if value), lost=', '.join(map(str, lost))),
            yes=_('Replace'), no=_('Leave as it is')):
        return
    ctx.record.update(found)
