"""
A service that calls when something happens: a hosted form, with a signed body.

    uv run scripts/gateway_webhook.py

The demo runs in another terminal (uv run server_fastapi.py), with
secrets.example/gateways.yaml copied into secrets/. The declaration is in
plugins/demo_gateways/gateways.yaml; what arrives is then in Sales, Requests.
"""
import hashlib
import hmac
import json
import time

from _http import SECRETS, send

PATH = '/hooks/forms/submitted'
SECRET = SECRETS['forms']['formservice']
event = {'event': 'form.submitted', 'submission': {
    'id': 'sub_1', 'contact': {'name': 'Brown, Oliver', 'email': 'oliver@example.com'},
    'answers': [{'question': 'How can we help?', 'text': 'A quote for 200 folders'}]}}


def signed(body, secret=SECRET, at=None):
    """The headers of the service: the time, and the HMAC of `time.body`."""
    stamp = str(int(at or time.time()))
    mac = hmac.new(secret.encode(), f'{stamp}.'.encode() + body, hashlib.sha256).hexdigest()
    return {'X-Timestamp': stamp, 'X-Signature': f'sha256={mac}'}


body = json.dumps(event).encode()
send('A form was filled in', PATH, body, signed(body))

print('\nWhat is refused:')
send('No signature', PATH, body)
send('Signed with another secret', PATH, body, signed(body, 'another'))
send('Changed on the way', PATH, body.replace(b'200', b'900'), signed(body))
send('An old one, sent again', PATH, body, signed(body, at=time.time() - 3600))
