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
import json
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional

from kitebase import tokens
from kitebase.errors import Refusal
from kitebase.i18n import _
from kitebase.querybuilder import JSONEncoder
from kitebase.registry import Registry, caller
from kitebase.web import WebReply, WebRequest, sign, unsign

Gateway = Dict[str, Any]
Context = Dict[str, Any]
Identify = Callable[[Any, Gateway, WebRequest], Optional[Context]]
Own = Callable[[Any, Gateway, WebRequest], Dict[str, Any]]


@dataclass(frozen=True)
class Identity:
    identify: Identify
    routes: Dict[str, Own] = field(default_factory=dict)     # answered with POST


@dataclass(frozen=True)
class Reply:
    answer: Callable[[Dict[str, Any]], WebReply]
    refuse: Callable[[int, str], WebReply]


IDENTITIES: Registry[Identity] = Registry('gateway identities', 'gateway identity')
REPLIES: Registry[Reply] = Registry('gateway replies', 'gateway reply')


def add_identity(name: str, identify: Identify, routes: Optional[Dict[str, Own]] = None) -> None:
    IDENTITIES.add(name, Identity(identify, routes or {}), owner=caller())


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
