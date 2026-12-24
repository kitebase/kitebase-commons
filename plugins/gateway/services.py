"""
The `services:` root: the APIs of others, each request an operation of kitebase.

A service is an address, a key and the requests it answers. Each request is
registered as an operation under its own name, with its own permission: a form,
a report or a cron calls it like any other, and only the declaration knows that
a network is behind it. Code of the server may skip the envelope:

    from gateway.services import ask
    found = ask('vies_vat', country='IT', number='01234567890')

Whoever calls gives values, never an address: the host, the path and the fields
are those of the declaration, and an answer that sends elsewhere is refused. The
key is read from `secrets/services.yaml` at every call and is never logged, nor
are the values.
"""
import http.client
import json
import logging
import re
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import quote, urlencode, urlsplit

import kitebase.utils
from kitebase import secrets
from kitebase.diagnostics import make_issue
from kitebase.endpoints import endpoint
from kitebase.errors import Invalid, NotFound, Unavailable
from kitebase.i18n import _, _f
from kitebase.pages import strip_meta
from kitebase.querybuilder import JSONEncoder
from kitebase.sections import register_section

from gateway.gateways import fill

log = logging.getLogger('kitebase')

ROOT = 'services'
SECRETS = 'services'
SERVICE_KEYS = frozenset({'label', 'url', 'timeout', 'headers', 'key', 'requests'})
REQUEST_KEYS = frozenset({'access', 'method', 'path', 'query', 'body', 'rows', 'columns', 'doc'})
KEY_PLACES = (frozenset({'header'}), frozenset({'header', 'prefix'}), frozenset({'query'}))
TIMEOUT = 10                        # seconds without a byte
MAX_ANSWER = 10 * 1024 * 1024
RETRY_AFTER = 0.5                   # seconds before the one retry of a GET
TIMED_OUT, OFFLINE = 'timeout', 'no connection'
PASSING = (502, 503, 504)           # a server that may answer a moment later

_FIELD = re.compile(r'\{([A-Za-z_]\w*)\}')


def declared(app: Any) -> Dict[str, Dict[str, Any]]:
    """The services of the application by name, with their defaults."""
    found = strip_meta((getattr(app.plugins, 'data', None) or {}).get(ROOT) or {})
    return {name: {'timeout': TIMEOUT, 'label': name, **service, 'name': name,
                   'requests': service.get('requests') or {}}
            for name, service in found.items() if isinstance(service, dict)}


# ── The request ──────────────────────────────────────────────────────────────

def _path(template: str, values: Dict[str, Any]) -> str:
    """The path with its `{name}` filled: a value stays inside its segment."""
    filled = _FIELD.sub(lambda m: quote(_text(fill(f'${m[1]}', values)), safe=''), template)
    if {'.', '..'} & set(filled.split('/')):
        raise Invalid(_('A value of the request is not valid'))
    return filled


def _text(value: Any) -> str:
    return str(value).lower() if isinstance(value, bool) else str(value)


def _key(service: Dict[str, Any]) -> str:
    try:
        key = secrets.get(SECRETS, service['name'])
    except secrets.SecretError as e:
        log.error("service '%s': %s", service['name'], e)
        key = None
    # Checked here: the library would name the value in its own error
    if not isinstance(key, str) or not (key.isascii() and key.isprintable()) or not key:
        raise Unavailable(_f('{service}: the key of the service is missing or not valid',
                             service=service['label']))
    return key


def _build(service: Dict[str, Any], request: Dict[str, Any],
           values: Dict[str, Any]) -> urllib.request.Request:
    query = {k: _text(v) for k, v in fill(request.get('query') or {}, values).items() if v is not None}
    headers = {'Accept': 'application/json', 'User-Agent': 'kitebase',
               **(service.get('headers') or {})}
    place = service.get('key')
    if place:
        key = _key(service)
        if 'query' in place:
            query[place['query']] = key
        else:
            headers[place['header']] = f"{place['prefix']} {key}" if place.get('prefix') else key
    body = None
    if 'body' in request:
        body = json.dumps(fill(request['body'], values), cls=JSONEncoder).encode()
        headers['Content-Type'] = 'application/json'
    url = service['url'].rstrip('/') + _path(request['path'], values)
    return urllib.request.Request(url + (f'?{urlencode(query)}' if query else ''),
                                  data=body, headers=headers, method=request.get('method', 'GET'))


# ── The call ─────────────────────────────────────────────────────────────────

class _Elsewhere(Exception):
    """The service answered with an address that is not its own."""


class _SameOrigin(urllib.request.HTTPRedirectHandler):
    """Followed, a redirect to another host would take the key there, or bring
    the server to an address nobody declared."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        if urlsplit(newurl)[:2] != urlsplit(req.full_url)[:2]:
            raise _Elsewhere(urlsplit(newurl).netloc)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_SameOrigin)


def _send(request: urllib.request.Request, timeout: float) -> Tuple[int, bytes]:
    """The status and the body, whatever the status."""
    try:
        with _opener.open(request, timeout=timeout) as reply:
            return reply.status, reply.read(MAX_ANSWER + 1)
    except urllib.error.HTTPError as e:
        with e:
            return e.code, b''


def _call(service: Dict[str, Any], operation: str, request: urllib.request.Request) -> Any:
    """The JSON the service answers, or a refusal that says what went wrong."""
    label = service['label']
    tries = 2 if request.get_method() == 'GET' else 1
    while True:
        tries -= 1
        started = time.perf_counter()
        status, body, failure = 0, b'', None
        try:
            status, body = _send(request, service['timeout'])
        except _Elsewhere as e:
            failure = f'sends to {e}'
        except (OSError, http.client.HTTPException) as e:
            reason = getattr(e, 'reason', e)
            failure = TIMED_OUT if isinstance(reason, TimeoutError) else OFFLINE
            log.debug("service '%s': %s", service['name'], type(reason).__name__)
        fine = 200 <= status < 300 or status == 404
        log.log(logging.INFO if fine else logging.WARNING, "service '%s' %s -> %s in %dms",
                service['name'], operation, failure or status, (time.perf_counter() - started) * 1000)
        passing = failure == OFFLINE or status in PASSING
        if not (passing and tries):
            break
        time.sleep(RETRY_AFTER)

    if 200 <= status < 300:
        if len(body) > MAX_ANSWER:
            raise Unavailable(_f('{service} answered with too much data', service=label), code=502)
        try:
            return json.loads(body) if body.strip() else None
        except ValueError:
            raise Unavailable(_f('{service} answered something that is not JSON', service=label),
                              code=502) from None
    if status == 404:
        raise NotFound(_f('{service} has nothing for this request', service=label))
    if status == 429:
        raise Unavailable(_f('{service} has had too many requests: try again later', service=label))
    if status in (401, 403) and service.get('key'):
        raise Unavailable(_f('{service} does not accept the key of this application', service=label),
                          code=502)
    if failure == TIMED_OUT:
        raise Unavailable(_f('{service} did not answer within {n} seconds', service=label,
                             n=service['timeout']), code=504)
    if passing:
        raise Unavailable(_f('{service} is not reachable now', service=label))
    raise Unavailable(_f('{service} did not accept the request ({said})', service=label,
                         said=failure or status),
                      code=502)


# ── The answer ───────────────────────────────────────────────────────────────

def pick(data: Any, path: str) -> Any:
    """What is at `a.b.0` of a JSON answer, or None."""
    for part in path.split('.'):
        if isinstance(data, dict):
            data = data.get(part)
        elif isinstance(data, list) and part.isdigit() and int(part) < len(data):
            data = data[int(part)]
        else:
            return None
    return data


def _shape(service: Dict[str, Any], request: Dict[str, Any], answer: Any) -> Any:
    """The rows of the answer, or its one record, with the names of the declaration."""
    columns = request.get('columns')

    def record(item: Any) -> Any:
        return {name: pick(item, path) for name, path in columns.items()} if columns else item

    if 'rows' not in request:
        return record(answer)
    rows = pick(answer, request['rows']) if request['rows'] else answer
    if not isinstance(rows, list):
        raise Unavailable(_f('{service} answered in a form that is not the expected one',
                             service=service['label']), code=502)
    return [record(row) for row in rows]


# ── The operations ───────────────────────────────────────────────────────────

def _find(app: Any, operation: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    for service in declared(app).values():
        if operation in service['requests']:
            return service, service['requests'][operation]
    raise LookupError(f"No service declares the request '{operation}'")


def ask(operation: str, /, **values: Any) -> Any:
    """Make the request `operation` and return its rows or its record.

    Raises a refusal (kitebase.errors) when the service has nothing, does not
    answer or does not accept the request. No permission is checked: the code
    that asks answers for it.
    """
    service, request = _find(kitebase.utils.get_app(), operation)
    return _shape(service, request, _call(service, operation, _build(service, request, values)))


def _takes(node: Any) -> List[str]:
    """The names a declaration waits for, `name?` when it may be missing."""
    if isinstance(node, dict):
        return [name for value in node.values() for name in _takes(value)]
    if isinstance(node, list):
        return [name for value in node for name in _takes(value)]
    return [node[1:]] if isinstance(node, str) and node.startswith('$') else []


def _describe(service: Dict[str, Any], request: Dict[str, Any]) -> str:
    """What the catalogue of the operations says of a request."""
    takes = _FIELD.findall(str(request.get('path'))) + _takes([request.get('query'), request.get('body')])
    gives = ', '.join(request.get('columns') or {}) or 'the answer as it comes'
    return '\n\n'.join(filter(None, [
        f"{request.get('method', 'GET')} {request.get('path')} of {service['label']}.", request.get('doc'),
        f"Takes: {', '.join(dict.fromkeys(takes)) or 'nothing'}. "
        f"Answers {'rows: ' if 'rows' in request else ''}{gives}."]))


def _operation(name: str, doc: str) -> Callable[[Dict[str, Any]], Dict[str, Any]]:
    def run(data: Dict[str, Any]) -> Dict[str, Any]:
        # The envelope is explicit: an answer with a `status` of its own is data
        return {'status': 'success', 'data': ask(name, **data)}
    run.__doc__ = doc
    return run


def register(app: Any) -> None:
    """One operation for each request of the services: all of them, or none."""
    owners: Dict[str, Dict[str, Any]] = {}
    for service in declared(app).values():
        for name in service['requests']:
            if name in owners:
                raise ValueError(f"services '{owners[name]['name']}' and '{service['name']}' "
                                 f"declare the same request '{name}'")
            owners[name] = service
    for name, service in owners.items():
        request = service['requests'][name]
        if isinstance(request, dict):       # `check` names one that is not
            endpoint(name, access=request.get('access'))(_operation(name, _describe(service, request)))


# ── kitebase check ───────────────────────────────────────────────────────────

def check(app: Any) -> List[Dict[str, Any]]:
    issues = []

    def wrong(path: str, message: str, severity: str = 'error') -> None:
        issues.append(make_issue(severity, 'service', f'{ROOT}.{path}', message, 'gateway'))

    def unknown(path: str, node: Dict[str, Any], known: frozenset) -> None:
        for key in sorted(set(node) - known):
            wrong(f'{path}.{key}', f"'{key}' is not a key here: {', '.join(sorted(known))}", 'warning')

    for name, service in declared(app).items():
        unknown(name, {k: v for k, v in service.items() if k != 'name'}, SERVICE_KEYS)
        url = urlsplit(str(service.get('url') or ''))
        if url.scheme not in ('http', 'https') or not url.netloc or url.query:
            wrong(f'{name}.url', 'the address of the service, https://host/path')
        place = service.get('key')
        if place is not None:
            if not isinstance(place, dict) or frozenset(place) not in KEY_PLACES:
                wrong(f'{name}.key', 'where the key goes: {header: X-Api-Key}, '
                                     '{header: Authorization, prefix: Bearer} or {query: apikey}')
            elif url.scheme == 'http' and url.hostname not in ('localhost', '127.0.0.1'):
                wrong(f'{name}.url', 'a key travels readable over http', 'warning')
            missing = _missing_key(name)
            if missing:
                wrong(f'{name}.key', missing, 'warning')
        for operation, request in service['requests'].items():
            at = f'{name}.requests.{operation}'
            if not isinstance(request, dict):
                wrong(at, 'a request is a map: access, path, columns')
                continue
            unknown(at, request, REQUEST_KEYS)
            if not request.get('access'):
                wrong(at, 'access: is missing, the permission calling it asks')
            if not str(request.get('path') or '').startswith('/'):
                wrong(f'{at}.path', 'the path starts with /')
            if request.get('method', 'GET') not in ('GET', 'POST'):
                wrong(f'{at}.method', 'a request is a GET or a POST')
            elif 'body' in request and request.get('method') != 'POST':
                wrong(f'{at}.body', 'a body goes with method: POST')
    return issues


def _missing_key(name: str) -> Optional[str]:
    try:
        secrets.get(SECRETS, name)
    except secrets.SecretError as e:
        return str(e)
    return None


# No vocabulary: `query`, `body` and `columns` have the names of the service,
# and `check` knows the rest.
register_section(ROOT, check=check)
register(kitebase.utils.get_app())
