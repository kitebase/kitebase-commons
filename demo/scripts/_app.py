"""The demo application for a script: declared, without its database, and asked
as the administrator."""
import os
import sys
from pathlib import Path

DEMO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEMO))
os.chdir(DEMO)
os.environ.setdefault('KITEBASE_SECRETS', 'secrets.example')

import kite                                                             # noqa: E402

app, _plugins = kite.setup(generate=False)
app.plugins.load_all_locales()
ADMIN = {'id': 1, 'username': 'admin', 'is_active': True, 'is_admin': True}


def call(operation, **values):
    """Call an operation and print what a client would receive."""
    print(f"\n{operation} {values}")
    reply = app.call(operation, values, context=ADMIN)
    if reply['status'] == 'success':
        print('  ', reply['data'])
    else:
        print(f"   {reply['code']}: {reply['message']}")
    return reply
