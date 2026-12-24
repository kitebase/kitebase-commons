"""
Who is calling and how to answer: the two choices a gateway names.

    add_identity('terminal_token', identify, routes={'token': issue})
    add_reply('command', answer, refuse)

An identity is `identify(app, gateway, request) -> context`: the context of a
kitebase user, or a Refusal. It may answer routes of its own under the prefix,
the one that hands out a token among them.

A reply is a pair: `answer(result) -> WebReply` for what an operation gave,
`refuse(status, message) -> WebReply` for everything else.

A plugin adds its own by name, and a gateway names it in YAML.
"""
import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Tuple

from kitebase import secrets, tokens
from kitebase.errors import Refusal
from kitebase.i18n import _
from kitebase.querybuilder import JSONEncoder
from kitebase.registry import Registry, caller
from kitebase.web import WebReply, WebRequest, sign, unsign

Gateway = Dict[str, Any]
Context = Dict[str, Any]
Identify = Callable[[Any, Gateway, WebRequest], Optional[Context]]
Own = Callable[[Any, Gateway, WebRequest], Dict[str, Any]]
Problems = Callable[[Gateway], Iterable[Tuple[str, str]]]


@dataclass(frozen=True)
class Identity:
    identify: Identify
    routes: Dict[str, Own] = field(default_factory=dict)     # answered with POST
    check: Optional[Problems] = None        # (key, what is wrong) of a gateway that names it
    body_only: bool = False                 # it vouches for the body, not for the URL


@dataclass(frozen=True)
class Reply:
    answer: Callable[[Dict[str, Any]], WebReply]
    refuse: Callable[[int, str], WebReply]


IDENTITIES: Registry[Identity] = Registry('gateway identities', 'gateway identity')
REPLIES: Registry[Reply] = Registry('gateway replies', 'gateway reply')


def add_identity(name: str, identify: Identify, routes: Optional[Dict[str, Own]] = None, *,
                 check: Optional[Problems] = None, body_only: bool = False) -> None:
    IDENTITIES.add(name, Identity(identify, routes or {}, check, body_only), owner=caller())


def add_reply(name: str, answer: Callable[[Dict[str, Any]], WebReply],
              refuse: Callable[[int, str], WebReply]) -> None:
    REPLIES.add(name, Reply(answer, refuse), owner=caller())


# ── Nobody ───────────────────────────────────────────────────────────────────
#
# For what is public by declaration: a route under it answers fixed data and
# runs no operation (gateways.check).

add_identity('none', lambda app, gateway, request: None)


# ── The token of a terminal ──────────────────────────────────────────────────
#
# POST <prefix>/token with `user` and `password` in the form gives a token, sent
# back in the form (`token`) or as a Bearer. It is signed for its gateway alone:
# the dispatcher and the other gateways refuse it, and this one refuses the
# token of a login. It carries the name and nothing else: the user is read again
# on every request, so an account switched off stops at once. An identity that
# keeps more in its token is made of the same pieces.

TOKEN_HOURS = 24


def _purpose(gateway: Gateway) -> str:
    return f"gateway.{gateway['name']}"


def _token_of(request: WebRequest) -> Optional[str]:
    bearer, _error = tokens.extract_bearer_token(request.headers.get('authorization'))
    return bearer or request.form.get('token')


def log_in(app: Any, request: WebRequest) -> str:
    """The user the form names, once the password is right."""
    username = request.form.get('user') or ''
    result = app.call('auth', {'username': username, 'password': request.form.get('password') or ''},
                      context=None)
    if result.get('status') != 'success':
        raise Refusal(result.get('message') or _('Invalid credentials'), code=401)
    return username


def issue(gateway: Gateway, value: str) -> str:
    """A token that brings `value` back to this gateway. The value travels readable."""
    return sign(value, _purpose(gateway))


def redeem(gateway: Gateway, request: WebRequest) -> str:
    """The value of the token the request carries."""
    hours = gateway.get('token_hours') or TOKEN_HOURS
    value = unsign(_token_of(request), _purpose(gateway), int(hours * 3600))
    if value is None:
        raise Refusal(_('The token is missing, expired or not of this gateway'), code=401)
    return value


def user_context(app: Any, username: str) -> Context:
    """The context of a user as it is now, refused when the account is off."""
    config = app.plugins.config
    fields = tokens.context_fields(config.get('authentication', {}), default=['id'])
    user = tokens.reload_user_context(config, {'src': 'login', 'username': username}, fields)
    if not user:
        raise Refusal(_('Account is inactive'), code=401)
    return {**user, 'username': username}


add_identity('terminal_token',
             lambda app, gateway, request: user_context(app, redeem(gateway, request)),
             routes={'token': lambda app, gateway, request:
                     {'token': issue(gateway, log_in(app, request))}})


# ── The secrets of the callers ───────────────────────────────────────────────
#
# secrets/gateways.yaml, by gateway and by user: who calls is the user whose
# secret it shows. A list holds the new one beside the old while it changes.
#
#     shop:
#       webshop: a-long-random-text

SECRETS = 'gateways'


def _callers(gateway: Gateway) -> Iterator[Tuple[str, bytes]]:
    """Every (user, secret) of a gateway."""
    declared = secrets.get(SECRETS, gateway['name'])
    if not isinstance(declared, dict):
        raise secrets.SecretError(f"{SECRETS}.yaml, '{gateway['name']}': a map of user: secret")
    for user, held in declared.items():
        for secret in held if isinstance(held, list) else [held]:
            if not isinstance(secret, str) or not secret:
                raise secrets.SecretError(f"{SECRETS}.yaml, '{gateway['name']}': the secret of "
                                          f"'{user}' is a text, in quotes when it is all digits")
            yield str(user), secret.encode()


def _who(app: Any, gateway: Gateway, shows: Callable[[bytes], bool]) -> Optional[Context]:
    """The user whose secret the request shows. Every secret is tried, so that
    the time it takes does not say which one was close."""
    found = [user for user, secret in list(_callers(gateway)) if shows(secret)]
    return user_context(app, found[0]) if found else None


def _no_secrets(gateway: Gateway) -> List[Tuple[str, str]]:
    try:
        return [] if list(_callers(gateway)) else [('identity', f"no caller in {SECRETS}.yaml")]
    except secrets.SecretError as e:
        return [('identity', str(e))]


# ── A key in a header ────────────────────────────────────────────────────────
#
# For another program, which can keep a secret; a browser cannot.
# `key: {header: X-Api-Key}` is the default, `{header: Authorization, prefix:
# Bearer}` the other usual shape. Never in the URL, which every log keeps.

KEY = {'header': 'X-Api-Key'}


def _by_key(app: Any, gateway: Gateway, request: WebRequest) -> Context:
    place = gateway.get('key') or KEY
    sent = request.headers.get(place['header'].lower()) or ''
    if place.get('prefix'):
        scheme, _space, sent = sent.partition(' ')
        if scheme.lower() != place['prefix'].lower():
            sent = ''
    who = _who(app, gateway, lambda secret: hmac.compare_digest(sent.strip().encode(), secret))
    if who is None:
        raise Refusal(_('The key is missing or not valid'), code=401)
    return who


def _check_key(gateway: Gateway) -> Iterator[Tuple[str, str]]:
    place = gateway.get('key') or KEY
    if not isinstance(place, dict) or not place.get('header') or set(place) - {'header', 'prefix'}:
        yield 'key', 'where the key is: {header: X-Api-Key} or {header: Authorization, prefix: Bearer}'
    yield from _no_secrets(gateway)


add_identity('api_key', _by_key, check=_check_key)


# ── A signed body ────────────────────────────────────────────────────────────
#
# For a webhook: the service signs what it sends with the secret it shares with
# us (HMAC SHA-256), and the secret itself never travels.
#
#     signature: { header: X-Signature, prefix: "sha256=", encoding: hex }
#
# With `timestamp: X-Timestamp` what is signed is `<timestamp>.<body>`, and a
# request older than `tolerance` seconds is refused: without it a request read
# on the way can be sent again. The signature covers the body alone, so nothing
# is read from the URL (`body_only`).

TOLERANCE = 300
ENCODINGS: Dict[str, Callable[[bytes], str]] = {
    'hex': bytes.hex, 'base64': lambda digest: base64.b64encode(digest).decode()}
SIGNATURE_KEYS = frozenset({'header', 'prefix', 'encoding', 'timestamp', 'tolerance'})


def _by_signature(app: Any, gateway: Gateway, request: WebRequest) -> Context:
    how = gateway['signature']
    refused = Refusal(_('The signature is missing or not valid'), code=401)
    sent = request.headers.get(how['header'].lower()) or ''
    # No body: nothing is signed. A multipart is one of these, its body is not kept
    if not sent or not request.body:
        raise refused
    signed = request.body
    if how.get('timestamp'):
        stamp = request.headers.get(how['timestamp'].lower()) or ''
        if not (stamp.isascii() and stamp.isdigit()) \
                or abs(time.time() - int(stamp)) > how.get('tolerance', TOLERANCE):
            raise refused
        signed = f'{stamp}.'.encode() + signed
    encode = ENCODINGS[how.get('encoding', 'hex')]

    def shows(secret: bytes) -> bool:
        ours = how.get('prefix', '') + encode(hmac.new(secret, signed, hashlib.sha256).digest())
        return hmac.compare_digest(sent.encode(), ours.encode())
    who = _who(app, gateway, shows)
    if who is None:
        raise refused
    return who


def _check_signature(gateway: Gateway) -> Iterator[Tuple[str, str]]:
    how = gateway.get('signature')
    if not isinstance(how, dict) or not how.get('header'):
        yield 'signature', 'where the signature is: {header: X-Signature, prefix: "sha256=", encoding: hex}'
    else:
        for key in sorted(set(how) - SIGNATURE_KEYS):
            yield f'signature.{key}', f"'{key}' is not a key here: {', '.join(sorted(SIGNATURE_KEYS))}"
        if how.get('encoding', 'hex') not in ENCODINGS:
            yield 'signature.encoding', f"one of {', '.join(ENCODINGS)}"
        if isinstance(how.get('tolerance', TOLERANCE), bool) \
                or not isinstance(how.get('tolerance', TOLERANCE), (int, float)):
            yield 'signature.tolerance', 'a number of seconds'
    yield from _no_secrets(gateway)


add_identity('signed_body', _by_signature, check=_check_signature, body_only=True)


# ── The reply to a command ───────────────────────────────────────────────────
#
# {success, value, message}, with the HTTP status saying it too: a client may
# read either.

def _json(body: Dict[str, Any], status: int) -> WebReply:
    return WebReply(json.dumps(body, cls=JSONEncoder, ensure_ascii=False), status,
                    'application/json')


add_reply('command',
          lambda result: _json({'success': True, **result}, 200),
          lambda status, message: _json({'success': False, 'error': True, 'message': message}, status))
