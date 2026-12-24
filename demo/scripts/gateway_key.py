"""
Another program with a key: an online shop that reads a product and leaves a request.

    uv run scripts/gateway_key.py [code]

The demo runs in another terminal (uv run server_fastapi.py), with
secrets.example/gateways.yaml copied into secrets/. The declaration is in
plugins/demo_gateways/gateways.yaml; the request is then in Sales, Requests.
"""
import json
import sys

from _http import SECRETS, send

KEY = {'X-Api-Key': SECRETS['shop']['webshop']}
code = sys.argv[1] if len(sys.argv) > 1 else 'CP-A4-80'
request = json.dumps({'name': 'Green, Emma', 'email': 'emma@example.com',
                      'message': 'Can you print our logo on the notebooks?'}).encode()

send(f'The name of the product {code}', f'/api/shop/product?code={code}', headers=KEY)
send('A request left by a visitor of the shop', '/api/shop/request', request, KEY)

print('\nWhat is refused:')
send('No key', f'/api/shop/product?code={code}')
send('Another key', f'/api/shop/product?code={code}', headers={'X-Api-Key': 'another'})
send('A value is missing', '/api/shop/product', headers=KEY)
send('A product that is not there', '/api/shop/product?code=MISSING', headers=KEY)
