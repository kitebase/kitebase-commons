"""A program that knows nothing of kitebase: it calls the demo over HTTP."""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import yaml

URL = 'http://localhost:8301'
SECRETS = yaml.safe_load((Path(__file__).resolve().parents[1] / 'secrets.example' / 'gateways.yaml')
                         .read_text(encoding='utf-8'))


def send(what, path, body=None, headers=None):
    """GET, or POST when there is a body, and print what comes back."""
    request = urllib.request.Request(URL + path, data=body, headers={
        **({'Content-Type': 'application/json'} if body is not None else {}), **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=10) as reply:
            status, text = reply.status, reply.read()
    except urllib.error.HTTPError as e:
        status, text = e.code, e.read()
    except OSError:
        sys.exit(f'Nobody answers at {URL}: start the demo first, uv run server_fastapi.py')
    try:
        shown = json.loads(text)
    except ValueError:
        shown = 'not JSON: is the demo running with the plugin demo_gateways?'
    print(f'\n{what}\n   {status} {shown}')
