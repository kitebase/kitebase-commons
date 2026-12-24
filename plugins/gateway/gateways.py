"""
The `gateways:` root: paths another program calls, each running an operation.

A request is turned into the call of a kitebase operation, through the same
door as any other (`app.call`): the permissions, the context and the log are
the ones of that door, and a gateway reads no data by itself.

What the caller sends arrives from the query string, a form or a JSON object,
and goes where the declaration says `$name`, or `$order.customer.name` inside a
JSON. A value takes the place of a whole
string and is a plain value or a file, never a piece of a query.
"""
import json
import logging
import re
from dataclasses import replace
from typing import Any, Dict, List, Union

import kitebase.utils
from kitebase.diagnostics import make_issue
from kitebase.endpoints import FileResult
from kitebase.errors import Invalid, NotFound, Refusal
from kitebase.http_common import file_headers
from kitebase.i18n import _, _f, set_locale
from kitebase.pages import strip_meta
from kitebase.sections import register_section
from kitebase.web import WebReply, WebRequest, register_web

from gateway.strategies import IDENTITIES, REPLIES

log = logging.getLogger('kitebase')

ROOT = 'gateways'
GATEWAY_KEYS = frozenset({'prefix', 'identity', 'reply', 'token_hours', 'key', 'signature',
                          'routes'})
ROUTE_KEYS = frozenset({'method', 'operation', 'params', 'value', 'answer', 'identity',
                        'reply'})
DEFAULTS = {'identity': 'terminal_token', 'reply': 'command'}

_PLACEHOLDER = re.compile(r'\$([A-Za-z_]\w*(?:\.\w+)*)(\??)')


def declared(app: Any) -> Dict[str, Dict[str, Any]]:
    """The gateways of the application by name, with their defaults."""
    found = strip_meta((getattr(app.plugins, 'data', None) or {}).get(ROOT) or {})
    return {name: {**DEFAULTS, **gateway, 'name': name, 'routes': gateway.get('routes') or {}}
            for name, gateway in found.items() if isinstance(gateway, dict)}


def bases(app: Any) -> List[str]:
    """Where the gateways are mounted: one without a prefix is declared, not open."""
    taken: Dict[str, str] = {}
    for name, gateway in declared(app).items():
        prefix = gateway.get('prefix')
        if not prefix:
            continue
        if prefix in taken:
            raise ValueError(f"gateways '{taken[prefix]}' and '{name}' have the same prefix {prefix}")
        taken[prefix] = name
    return list(taken)


# ── A request ────────────────────────────────────────────────────────────────

def received(request: WebRequest) -> Dict[str, Any]:
    """What the caller sent, by name: the query string, the form and its files, then JSON."""
    values = {**request.query, **request.form, **request.files}
    if request.headers.get('content-type', '').startswith('application/json') and request.body:
        try:
            sent = json.loads(request.body)
        except ValueError:
            raise Invalid(_('The body is not JSON'))
        if not isinstance(sent, dict):
            raise Invalid(_('The body must be a JSON object'))
        values.update(sent)
    return values


def _value(name: str, values: Dict[str, Any]) -> Any:
    """The value received under a name, or under the path of a nested one."""
    if name in values:
        return values[name]
    found: Any = values
    for step in name.split('.'):
        if isinstance(found, list):
            found = found[int(step)] if step.isdecimal() and int(step) < len(found) else None
        else:
            found = found.get(step) if isinstance(found, dict) else None
    return found


def fill(declaration: Any, values: Dict[str, Any]) -> Any:
    """The declaration with every `$name` replaced by the value received;
    `$name?` may be missing, and is None then."""
    if isinstance(declaration, dict):
        return {k: fill(v, values) for k, v in declaration.items()}
    if isinstance(declaration, list):
        return [fill(v, values) for v in declaration]
    named = _PLACEHOLDER.fullmatch(declaration) if isinstance(declaration, str) else None
    if not named:
        return declaration
    value = _value(named[1], values)
    if value is None or value == '':
        if named[2]:
            return None
        raise Invalid(_f("The parameter '{name}' is missing", name=named[1]))
    if isinstance(value, (dict, list)):
        raise Invalid(_f("The parameter '{name}' must be a plain value", name=named[1]))
    return value


def _result(route: Dict[str, Any], reply: Dict[str, Any]) -> Dict[str, Any]:
    """The value of a reply and what the operation said about it."""
    data = reply.get('data')
    if isinstance(data, list):
        if not data:
            raise NotFound(_('Not found'))
        data = data[0]
    if route.get('value'):
        data = data[route['value']]
    found = {'value': data}
    if reply.get('message'):
        found['message'] = reply['message']
    return found


def _run(app: Any, gateway: Dict[str, Any], request: WebRequest) -> Union[Dict[str, Any], FileResult]:
    own = IDENTITIES[gateway['identity']].routes.get(request.path)
    route = {'method': 'POST'} if own else gateway['routes'].get(request.path)
    if not isinstance(route, dict):
        raise NotFound(_f("No route '{path}'", path=request.path))
    if request.method != route.get('method', 'GET'):
        raise Refusal(_f("'{path}' does not answer to {method}",
                         path=request.path, method=request.method), code=405)
    if own:
        return own(app, gateway, request)
    if 'answer' in route:
        return dict(route['answer'])

    identity = route.get('identity', gateway['identity'])
    context = IDENTITIES[identity].identify(app, gateway, request)
    if IDENTITIES[identity].body_only:
        request = replace(request, query={})
    if context is None:
        raise ValueError(f"'{identity}' knows nobody, and an operation runs as somebody")
    set_locale(context.get('locale') or app.plugins.config.get('locale', 'en'))
    reply = app.call(route['operation'], fill(route.get('params') or {}, received(request)),
                     context=context)
    if reply.get('status') != 'success':
        code = reply.get('code')
        code = code if isinstance(code, int) and code >= 400 else 400
        # A failure is in the log with its request id; whoever calls gets that.
        raise Refusal(_f('The operation failed ({id})', id=reply.get('request_id') or '-')
                      if code == 500 else reply.get('message') or _('Not done'), code=code)
    if isinstance(reply.get('data'), FileResult):
        return reply['data']
    return _result(route, reply)


def handle(app: Any, request: WebRequest) -> WebReply:
    gateway = next(g for g in declared(app).values() if g.get('prefix') == request.base)
    route = gateway['routes'].get(request.path)
    shape = REPLIES[(route if isinstance(route, dict) else {}).get('reply', gateway['reply'])]
    set_locale(app.plugins.config.get('locale', 'en'))
    try:
        found = _run(app, gateway, request)
        if isinstance(found, FileResult):
            return WebReply(found.content, 200, found.mime, headers=file_headers(found))
        return shape.answer(found)
    except Refusal as e:
        return shape.refuse(e.code, e.message)
    except Exception:
        log.exception("gateway '%s' failed on %r", gateway['name'], request.path)
        return shape.refuse(500, _('The request could not be answered'))


# ── kitebase check ───────────────────────────────────────────────────────────

def check(app: Any) -> List[Dict[str, Any]]:
    issues = []

    def wrong(path: str, message: str, severity: str = 'error') -> None:
        issues.append(make_issue(severity, 'gateway', f'{ROOT}.{path}', message, 'gateway'))

    def unknown(path: str, node: Dict[str, Any], known: frozenset) -> None:
        for key in sorted(set(node) - known):
            wrong(f'{path}.{key}', f"'{key}' is not a key here: {', '.join(sorted(known))}", 'warning')

    for name, gateway in declared(app).items():
        unknown(name, {k: v for k, v in gateway.items() if k != 'name'}, GATEWAY_KEYS)
        identity = IDENTITIES.get(gateway['identity'])
        if identity is None:
            wrong(f'{name}.identity', f"no identity '{gateway['identity']}': one of {', '.join(IDENTITIES)}")
        if gateway['reply'] not in REPLIES:
            wrong(f'{name}.reply', f"no reply '{gateway['reply']}': one of {', '.join(REPLIES)}")
        named = [gateway['identity'], *(r.get('identity') for r in gateway['routes'].values()
                                        if isinstance(r, dict))]
        for who in dict.fromkeys(n for n in named if n in IDENTITIES):
            for key, message in (IDENTITIES[who].check or (lambda _gateway: ()))(gateway):
                # The secrets are of the installation, the rest of the declaration
                wrong(f'{name}.{key}', message, 'warning' if key == 'identity' else 'error')
        for path, route in gateway['routes'].items():
            at = f'{name}.routes.{path}'
            if not isinstance(route, dict):
                wrong(at, 'a route is a map: operation and params, or answer')
                continue
            unknown(at, route, ROUTE_KEYS)
            if identity and path in identity.routes:
                wrong(at, f"'{path}' is answered by the identity {gateway['identity']}")
            if route.get('method', 'GET') not in ('GET', 'POST'):
                wrong(f'{at}.method', 'a route answers to GET or to POST')
            who = route.get('identity', gateway['identity'])
            if who not in IDENTITIES:
                wrong(f'{at}.identity', f"no identity '{who}': one of {', '.join(IDENTITIES)}")
            if 'reply' in route and route['reply'] not in REPLIES:
                wrong(f'{at}.reply', f"no reply '{route['reply']}': one of {', '.join(REPLIES)}")
            if 'answer' in route:
                if 'operation' in route or not isinstance(route['answer'], dict):
                    wrong(at, 'answer: is a map of fixed data, and takes the place of operation:')
                continue
            operation = route.get('operation')
            if not operation:
                wrong(at, 'neither operation: nor answer:')
            elif operation not in app.dispatcher.endpoints:
                wrong(f'{at}.operation', f"no operation '{operation}'")
            elif who == 'none':
                wrong(at, 'an operation runs as somebody: identity none is for answer:')
            elif who in IDENTITIES and IDENTITIES[who].body_only and route.get('method') != 'POST':
                wrong(f'{at}.method', f'{who} vouches for a body: method: POST')
            elif operation == 'query' and not route.get('value'):
                wrong(at, 'value: is missing, the field of the row to answer')
    return issues


# No vocabulary: `params` belongs to the operation, and `check` knows the rest.
register_section(ROOT, check=check)
register_web('gateways', handle, base=lambda config: bases(kitebase.utils.get_app()))
