"""The rules of a tax code, on every port that writes one.

The standard rate is a rate above zero, and every other category taxes
nothing: the European standard says so (EN 16931), and a code that said
otherwise would compute a tax its category denies.
"""
from decimal import Decimal

from kitebase.flow import on_write
from kitebase.i18n import _


@on_write('TaxCode')
def tax_code_rules(ctx):
    if ctx.mode == 'delete':
        return
    rate = Decimal(str(ctx.record.get('rate') or 0))
    if ctx.record.get('category', 'S') == 'S':
        if rate <= 0:
            ctx.stay(_('A code at the standard rate needs a rate above zero'))
    elif rate != 0:
        ctx.stay(_('Only a code at the standard rate has a rate: the others tax nothing'))
