"""
The forms of a site: what a stranger may send, and where it goes.

A form is `forms/<name>.yaml` in the folder of the site, and a page names it with
the widget `form`:

    fields:
      - {name: name, label: Your name, required: true}
      - row:                                  # side by side where there is room
          - {name: zip, label: ZIP, width: 1}
          - {name: city, label: City, width: 3}
      - {name: email, type: email, label: Email, required: true}
      - {name: message, type: textarea, label: Message, required: true, max: 2000}
    button: Send
    done: Thank you, we will write back.      # what shows once it has left
    fallback: Write to info@example.com       # in place of the form, with no script
    endpoint: crm_request_send                # gets the fields as its parameters
    params: {campaign: Website}               # and these, which the browser never sees
    mail: {account: office, to: info@example.com, subject: "From the site: {name}",
           reply_to: email}                   # the field the answer goes to
    messages: {required: Please fill this in} # instead of words.py

The browser sends only the values: what is asked, whom it goes to and what it is
called are read here, from the file. It is the first door open to anyone, so a
request passes these in order: it comes from a page of this site, or of one listed
in `website: forms: origins:`; the trap, a field no person sees, is empty; the
fields declared are right, and any other is dropped; a small computation was done
for it, once (`challenge`). What a stranger writes is text for whoever gets it,
never HTML nor markdown.

The computation is a proof of work: the server signs the hash of a salt and a
secret number, the browser finds the number by trying, a fraction of a second for
a person and a cost for whoever sends thousands. No third party and no cookie. A
solution is good for an hour and once: those used are kept in this process until
they expire.
"""
import hashlib
import json
import logging
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

import kitebase.utils
from kitebase.errors import Refusal
from kitebase.web import WebReply, WebRequest, sign, unsign

from website.engine import FIELD, NAME, PageNotFound, SiteError, _read

log = logging.getLogger('kitebase')

TYPES = ('text', 'email', 'tel', 'number', 'date', 'textarea', 'select', 'checkbox')
MAX = {'textarea': 5000}        # characters, MAX_LINE for the others
MAX_LINE = 200
TRAP = 'homepage'               # a name a program fills in
PROOF = ('token', 'number')     # what the script adds to the fields
PURPOSE = 'website.form'
PROOF_AGE = 3600                # seconds a computation is good for
PROOF_RANGE = 100_000           # the numbers to try, half of them on average

MESSAGES = {
    'required': 'This is needed.',
    'email': 'This is not an email address.',
    'number': 'This is not a number.',
    'date': 'This is not a date.',
    'option': 'This is not one of the choices.',
    'long': 'This is too long: {max} characters at most.',
    'failed': 'It could not be sent. Please try again later.',
    'sending': 'Sending...',
}
EMAIL = re.compile(r'^[^\s@,;:<>()\[\]"\\]+@[^\s@,;:<>()\[\]"\\]+\.[^\s@,;:<>()\[\]"\\]+$')
KEYS = {'fields', 'button', 'done', 'fallback', 'endpoint', 'params', 'mail', 'messages'}
FIELD_KEYS = {'name', 'type', 'label', 'required', 'max', 'width', 'options', 'help',
              'placeholder', 'autocomplete'}
MAIL_KEYS = {'account', 'to', 'cc', 'subject', 'reply_to'}


@dataclass
class Input:
    name: str
    label: str
    type: str = 'text'
    required: bool = False
    max: int = MAX_LINE
    width: float = 1
    options: Dict[str, str] = field(default_factory=dict)       # select: value -> label
    help: str = ''
    placeholder: str = ''
    autocomplete: str = ''


@dataclass
class Form:
    name: str
    rows: List[List[Input]]
    button: str
    done: str
    fallback: str
    messages: Dict[str, str]
    endpoint: Optional[str] = None
    mail: Optional[Dict[str, Any]] = None
    params: Dict[str, Any] = field(default_factory=dict)    # for the endpoint, beside the fields

    @property
    def inputs(self) -> List[Input]:
        return [i for row in self.rows for i in row]


# ── The declaration ──────────────────────────────────────────────────────────

def _input(raw: Any, where: str) -> Input:
    if not isinstance(raw, dict) or not isinstance(raw.get('name'), str):
        raise SiteError(f"{where}: a field is a mapping with a name, as in "
                        f"{{name: email, type: email, label: Email}}")
    name = raw['name']
    where = f'{where} {name}'
    unknown = set(raw) - FIELD_KEYS
    if unknown:
        raise SiteError(f"{where}: {', '.join(sorted(unknown))}: not among {', '.join(sorted(FIELD_KEYS))}")
    if not re.match(r'^[a-z][a-z0-9_]*$', name) or name == TRAP or name in PROOF:
        raise SiteError(f"{where}: a name is lowercase letters, digits and _, and none of "
                        f"{', '.join((TRAP, *PROOF))}")
    kind = raw.get('type', 'text')
    if kind not in TYPES:
        raise SiteError(f"{where}: type {kind!r} is not one of {', '.join(TYPES)}")
    options = raw.get('options') or {}
    if isinstance(options, list):
        options = {o: o for o in options}
    if (kind == 'select') != bool(options) or not isinstance(options, dict):
        raise SiteError(f"{where}: a select, and only a select, lists its options")
    for key in ('max', 'width'):
        value = raw.get(key, 1)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            raise SiteError(f"{where}: {key}: a number over 0, not {value!r}")
    return Input(name, str(raw.get('label') or name), kind, bool(raw.get('required')),
                 int(raw.get('max', MAX.get(kind, MAX_LINE))), raw.get('width', 1),
                 {str(k): str(v) for k, v in options.items()}, str(raw.get('help') or ''),
                 str(raw.get('placeholder') or ''), str(raw.get('autocomplete') or ''))


def load_form(root: Path, name: str, say: Callable[[str], str] = str) -> Form:
    """The form `forms/<name>.yaml` of a site; a mistake in it is an error that says where."""
    path = root / 'forms' / f'{name}.yaml'
    if not NAME.match(name or '') or not path.is_file():
        raise PageNotFound(f"No form '{name}' (forms/{name}.yaml)")
    where = f'forms/{name}.yaml'
    data = _read(path, where)
    if not isinstance(data, dict) or not isinstance(data.get('fields'), list) or not data['fields']:
        raise SiteError(f"{where}: a form is a mapping with its `fields`, a list")
    unknown = set(data) - KEYS
    if unknown:
        raise SiteError(f"{where}: {', '.join(sorted(unknown))}: not among {', '.join(sorted(KEYS))}")

    rows = []
    for raw in data['fields']:
        if isinstance(raw, dict) and 'row' in raw:
            if len(raw) > 1 or not isinstance(raw['row'], list) or not raw['row']:
                raise SiteError(f"{where}: row: holds a list of fields, and nothing beside it")
            rows.append([_input(r, where) for r in raw['row']])
        else:
            rows.append([_input(raw, where)])
    names = [i.name for row in rows for i in row]
    if len(set(names)) < len(names):
        raise SiteError(f"{where}: two fields have one name")

    messages = data.get('messages') or {}
    if not isinstance(messages, dict) or set(messages) - set(MESSAGES):
        raise SiteError(f"{where}: messages: a mapping of {', '.join(MESSAGES)}")
    mail, endpoint = data.get('mail'), data.get('endpoint')
    if mail is not None:
        if not isinstance(mail, dict) or set(mail) - MAIL_KEYS or \
                not all(mail.get(k) for k in ('account', 'to', 'subject')):
            raise SiteError(f"{where}: mail: an account, to and subject; cc and reply_to if wanted")
        if mail.get('reply_to') and mail['reply_to'] not in \
                [i.name for row in rows for i in row if i.type == 'email']:
            raise SiteError(f"{where}: mail.reply_to: the name of an email field of the form")
        lost = [m.group(1) for m in FIELD.finditer(str(mail['subject'])) if m.group(1) not in names]
        if lost:
            raise SiteError(f"{where}: mail.subject: {{{lost[0]}}} is not a field of the form")
    params = data.get('params') or {}
    if not isinstance(params, dict) or (params and not endpoint):
        raise SiteError(f"{where}: params: a mapping, for the endpoint")
    if set(params) & set(names):
        raise SiteError(f"{where}: params: {', '.join(sorted(set(params) & set(names)))}: "
                        f"a field of the form already")
    if not mail and not endpoint:
        raise SiteError(f"{where}: what is sent goes nowhere: name an endpoint or a mail")
    return Form(name, rows, str(data.get('button') or say('Send')), str(data.get('done') or say('Thank you.')),
                str(data.get('fallback') or say('This form needs JavaScript.')),
                {**{k: say(v) for k, v in MESSAGES.items()}, **{k: str(v) for k, v in messages.items()}}, endpoint, mail, params)


# ── The proof ────────────────────────────────────────────────────────────────

_USED: Dict[str, float] = {}        # the tokens spent -> when they expire
_LOCK = threading.Lock()


def _hash(salt: str, number: Any) -> str:
    return hashlib.sha256(f'{salt}{number}'.encode()).hexdigest()


def challenge(name: str) -> Dict[str, Any]:
    """What the browser has to find: the number whose hash with `salt` is `hash`."""
    salt = secrets.token_hex(12)
    target = _hash(salt, secrets.randbelow(PROOF_RANGE))
    return {'salt': salt, 'hash': target, 'range': PROOF_RANGE,
            'token': sign(f'{name}:{salt}:{target}', PURPOSE)}


def _proved(name: str, token: str, number: str) -> bool:
    parts = (unsign(token, PURPOSE, PROOF_AGE) or '').split(':')
    return len(parts) == 3 and parts[0] == name and number.isascii() and number.isdigit() and \
        len(number) < 10 and _hash(parts[1], int(number)) == parts[2]


def _spend(token: str) -> bool:
    """Take a token out of use; False when it already was."""
    with _LOCK:
        now = time.time()
        for old in [t for t, until in _USED.items() if until < now]:
            del _USED[old]
        if token in _USED:
            return False
        _USED[token] = now + PROOF_AGE
        return True


def _give_back(token: str) -> None:
    with _LOCK:
        _USED.pop(token, None)


# ── What was sent ────────────────────────────────────────────────────────────

def values(form: Form, sent: Dict[str, str]) -> Tuple[Dict[str, Any], Dict[str, str]]:
    """The declared fields as they are to be used, and what is wrong with them by name."""
    out: Dict[str, Any] = {}
    wrong: Dict[str, str] = {}
    for i in form.inputs:
        raw = sent.get(i.name, '')
        if i.type == 'checkbox':
            out[i.name] = bool(raw)
            if i.required and not raw:
                wrong[i.name] = form.messages['required']
            continue
        # Nothing a person types holds a control character; a line break in a
        # field of one line is how a header is slipped into a message.
        raw = raw.replace('\r\n', '\n').replace('\r', '\n')
        raw = ''.join(c if c.isprintable() or c in '\n\t' else ' ' for c in raw)
        value: Any = raw.strip() if i.type == 'textarea' else ' '.join(raw.split())
        out[i.name] = value or None
        if not value:
            if i.required:
                wrong[i.name] = form.messages['required']
        elif len(value) > i.max:
            wrong[i.name] = form.messages['long'].replace('{max}', str(i.max))
        elif i.type == 'email' and not EMAIL.match(value):
            wrong[i.name] = form.messages['email']
        elif i.type == 'select' and value not in i.options:
            wrong[i.name] = form.messages['option']
        elif i.type == 'number':
            if re.match(r'^-?\d+(\.\d+)?$', value, re.ASCII):
                out[i.name] = float(value) if '.' in value else int(value)
            else:
                wrong[i.name] = form.messages['number']
        elif i.type == 'date':
            try:
                out[i.name] = date.fromisoformat(value).isoformat()
            except ValueError:
                wrong[i.name] = form.messages['date']
    return out, wrong


def _shown(form: Form, i: Input, value: Any) -> str:
    if i.type == 'checkbox':
        return 'x'
    return i.options.get(value, str(value)) if i.type == 'select' else str(value)


def send_mail(form: Form, got: Dict[str, Any]) -> None:
    """The fields as a message, one after the other under their labels. They go in as
    the parameters of the message, which smtp writes as text whatever they hold."""
    from smtp.mailer import send

    mail = form.mail or {}
    given = {i.name: _shown(form, i, got[i.name]) for i in form.inputs if got[i.name] not in (None, False)}
    subject = FIELD.sub(lambda m: f'[[${m.group(1)}]]' if m.group(1) in given else '', str(mail['subject']))
    # The short answers one per line, a long one under its label; two spaces at the
    # end of a line are what keeps it a line in the HTML of the message.
    body = ''
    for i in form.inputs:
        if i.name in given:
            long = i.type == 'textarea'
            body += f'\n\n**{i.label}**\n\n[[${i.name}]]\n\n' if long else f'**{i.label}**: [[${i.name}]]  \n'
            if long:
                given[i.name] = given[i.name].replace('\n', '  \n')
    send({'account': mail['account'], 'to': mail['to'], 'cc': mail.get('cc'),
          'reply_to': given.get(mail.get('reply_to') or ''), 'subject': subject, 'body': body.strip(),
          'params': given})


def _deliver(form: Form, got: Dict[str, Any]) -> Optional[str]:
    """Hand the fields over; the words of a refusal for whoever sent them, or None."""
    if form.endpoint:
        reply = kitebase.utils.get_app().call(form.endpoint, {**got, **form.params})
        if reply.get('status') != 'success':
            log.warning("website: form '%s': endpoint %s answered %s (%s)", form.name, form.endpoint,
                        reply.get('code'), reply.get('message'))
            # A 400 is about what was written, and says what; anything else is ours.
            return str(reply.get('message')) if reply.get('code') == 400 else form.messages['failed']
    if form.mail:
        try:
            send_mail(form, got)
        except (Refusal, ImportError) as e:
            log.error("website: form '%s': the mail did not leave: %s", form.name, e)
            # With an endpoint the request is in already: sending it again would double it.
            return None if form.endpoint else form.messages['failed']
    return None


# ── The door ─────────────────────────────────────────────────────────────────

def _reply(data: Dict[str, Any], status: int = 200, origin: Optional[str] = None) -> WebReply:
    headers = {'Cache-Control': 'no-store', 'Vary': 'Origin'}
    if origin:
        headers['Access-Control-Allow-Origin'] = origin
    return WebReply(json.dumps(data), status, 'application/json', headers)


def answer(root: Path, name: str, request: WebRequest, origins: List[str],
           say: Callable[[str], str] = str) -> WebReply:
    """`GET _form/<name>` a computation to do, `POST _form/<name>` the fields."""
    origin = request.headers.get('origin')
    ours = bool(origin) and urlsplit(origin).netloc == request.headers.get('host')
    listed = origin if origin in origins else None
    if origin and not ours and not listed:
        log.warning("website: form '%s' refused to %s (website: forms: origins:)", name, origin)
        return _reply({'status': 'refused'}, 403)
    form = load_form(root, name, say)
    if request.method != 'POST':
        return _reply(challenge(name), 200, listed)
    if not origin:              # a browser always says it on a POST
        return _reply({'status': 'refused'}, 403)

    sent = request.form
    if sent.get(TRAP):
        log.info("website: form '%s': the trap was filled, nothing sent", name)
        return _reply({'status': 'done', 'message': form.done}, 200, listed)
    got, wrong = values(form, sent)
    if wrong:
        return _reply({'status': 'wrong', 'fields': wrong}, 422, listed)
    token = sent.get('token', '')
    if not _proved(name, token, sent.get('number', '')) or not _spend(token):
        return _reply({'status': 'unproved', 'message': form.messages['failed']}, 409, listed)
    try:
        refusal = _deliver(form, got)
    except Exception:
        _give_back(token)
        raise
    if refusal:
        _give_back(token)
        return _reply({'status': 'refused', 'message': refusal}, 400, listed)
    return _reply({'status': 'done', 'message': form.done}, 200, listed)
