"""A code taxed at zero says its nature: the electronic invoice refuses a line
at zero without one, and the code is where the line takes it from."""
from kitebase.flow import on_write
from kitebase.i18n import _


@on_write('TaxCode')
def nature_of_zero_rate(ctx):
    if ctx.mode == 'delete':
        return
    if ctx.record.get('category', 'S') != 'S' and not ctx.record.get('nature'):
        ctx.stay(_('A code that taxes nothing needs its nature, N1 to N7'))
