"""
A public service without a key: whose VAT number is it?

    uv run scripts/service_vies.py                    two companies and a wrong number
    uv run scripts/service_vies.py IT 01234567890

It needs the network. The request is declared in plugins/partners_vies/services.yaml.
"""
import sys

from _app import call

if len(sys.argv) == 3:
    call('vies_vat', country=sys.argv[1].upper(), number=sys.argv[2])
else:
    call('vies_vat', country='IT', number='00159560366')        # the name and the address
    call('vies_vat', country='DE', number='129273398')          # Germany says only that it is valid
    call('vies_vat', country='IT', number='00000000000')
