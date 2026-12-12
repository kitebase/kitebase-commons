"""
The details of who runs the system, read as one record.

    from company.identity import identity
    identity()['vat_number']

Every item of the `company` group, those a country plugin adds included, each
with the value the installation set, otherwise the catalog's default, which is
empty: a consumer finds every key and decides what a missing value means.
"""
from typing import Any, Dict

import kitebase.utils
from kitebase import settings

GROUP = 'company'


def identity() -> Dict[str, Any]:
    """The `company` group as a dict, by item name."""
    from settings.provider import catalog
    prefix = GROUP + '.'
    keys = [key for key in catalog(kitebase.utils.get_app()) if key.startswith(prefix)]
    return {key[len(prefix):]: settings.get(key) for key in keys}
