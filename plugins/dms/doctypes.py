"""The catalog of the document types: what a document is, and its fields.

The users who manage the documents write it from the interface, as any table;
these rules hold on every port that writes it. A code is the key the
envelopes use (`type: project`, `fields: {order_number: AB123}`): made from
the label when left empty, and never changed afterwards. Everything else is
free: labels, kinds, choices, adding and taking away. The envelopes are never
touched by the catalog, which is only how they are read: a field taken away
hides its values, and they come back with its code; a change of kind reads
the same values another way, and the card says which ones do not fit.

After each change the catalog is copied to `.types.yaml` at the dms root, so
an archive carries the meaning of its fields. The rebuild fills an empty
catalog from that file, or, the first time, from the types the application
proposes in config.yaml (`dms: types`), the same shape:

    dms:
      types:
        invoice:
          label: Invoice
          fields:
            - { code: number, label: Number }
            - { code: date, label: Date, kind: Date }
            - { code: kind, label: Kind, kind: Choice, choices: [goods, services] }
"""
import datetime
import re
from typing import Any, Dict, List, Optional

import yaml

import kitebase.utils
from kitebase import access
from kitebase.errors import Invalid
from kitebase.flow import on_write
from kitebase.i18n import _, _f

KINDS = ('String', 'Text', 'Integer', 'Decimal', 'Date', 'Boolean', 'Choice')
CATALOG = '.types.yaml'

_CODE = re.compile(r'^[a-z][a-z0-9_]{0,39}$')


def code_from(label: Any) -> str:
    """A code from a label: lower case, words joined by `_`."""
    words = re.findall(r'[a-z0-9]+', str(label or '').lower())
    code = '_'.join(words)[:40]
    if code and not code[0].isalpha():
        code = ('t_' + code)[:40]
    return code


def choice_list(value: Any) -> List[str]:
    """The choices of a Choice field, one per line or a list."""
    if isinstance(value, list):
        items = [str(v) for v in value]
    else:
        items = str(value or '').splitlines()
    return list(dict.fromkeys(i.strip() for i in items if i.strip()))


def _check_code(ctx, record: Dict[str, Any]) -> None:
    if ctx.mode == 'insert':
        record['code'] = (record.get('code') or '').strip() or code_from(record.get('label'))
        if not _CODE.match(record['code']):
            ctx.stay(_('A code is made of lower case letters, digits and _, starting with a letter'))
    elif str(record.get('code')) != str((ctx.original or {}).get('code')):
        ctx.stay(_('A code never changes: it is written in the envelopes. Take the type or '
                   'the field away and make a new one'))


@on_write('DocumentType')
def type_rules(ctx):
    if ctx.mode == 'delete':
        return
    _check_code(ctx, ctx.record)


@on_write('DocumentTypeField')
def field_rules(ctx):
    if ctx.mode == 'delete':
        return
    record = ctx.record
    _check_code(ctx, record)
    if record.get('kind') not in KINDS:
        record['kind'] = record.get('kind') or 'String'
        if record['kind'] not in KINDS:
            ctx.stay(_f('The kind is one of: {values}', values=', '.join(KINDS)))
    if record['kind'] == 'Choice':
        record['choices'] = '\n'.join(choice_list(record.get('choices'))) or None
        if not record['choices']:
            ctx.stay(_('A Choice needs its choices, one per line'))
    if ctx.mode == 'update' and str(record.get('type_id')) != str((ctx.original or {}).get('type_id')):
        ctx.stay(_('A field stays with its type'))
    type_id = record.get('type_id')
    if ctx.session is not None and isinstance(type_id, int) and type_id > 0:
        Field = kitebase.utils.get_app().models['DocumentTypeField']
        twin = ctx.session.query(Field).filter(Field.type_id == type_id,
                                               Field.code == record['code'])
        if record.get('id') is not None:
            twin = twin.filter(Field.id != record['id'])
        if twin.first() is not None:
            ctx.stay(_f('The type has a field {code} already', code=record['code']))


@on_write('DocumentType', 'after')
@on_write('DocumentTypeField', 'after')
def copy_to_disk(ctx):
    write_catalog()


# ── The catalog as data ───────────────────────────────────────────────────────

def catalog(session: Any = None) -> Dict[str, Dict[str, Any]]:
    """Every type with its fields, in order: {code: {label, help, fields}}."""
    app = kitebase.utils.get_app()
    Type, Field = app.models['DocumentType'], app.models['DocumentTypeField']

    def read(s):
        out: Dict[str, Dict[str, Any]] = {}
        for t in s.query(Type).order_by(Type.label):
            fields = s.query(Field).filter(Field.type_id == t.id) \
                .order_by(Field.sequence, Field.id).all()
            out[t.code] = {
                'label': t.label, 'help': t.help,
                'fields': [{'code': f.code, 'label': f.label, 'kind': f.kind,
                            **({'choices': choice_list(f.choices)} if f.kind == 'Choice' else {})}
                           for f in fields]}
        return out

    with access.system():
        if session is not None:
            return read(session)
        with app.get_session() as s:
            return read(s)


def write_catalog() -> None:
    """The copy of the catalog at the dms root."""
    from dms import disk, store
    app = kitebase.utils.get_app()
    data = {code: {k: v for k, v in t.items() if v not in (None, '', [])}
            for code, t in catalog().items()}
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    root = store.disk_of(app).root
    root.mkdir(parents=True, exist_ok=True)
    disk._atomic_write(root / CATALOG, text.encode('utf-8'))


def _read_file() -> Optional[Dict[str, Any]]:
    from dms import store
    path = store.disk_of(kitebase.utils.get_app()).root / CATALOG
    if not path.is_file():
        return None
    data = yaml.safe_load(path.read_text(encoding='utf-8'))
    return data if isinstance(data, dict) else None


def fill(session: Any, problems: List[Dict[str, Any]]) -> int:
    """An empty catalog filled from `.types.yaml`, or else from the types the
    application proposes: the rebuild's work, never over a catalog in use.
    What is not valid is reported and left out."""
    from dms import store
    app = kitebase.utils.get_app()
    Type, Field = app.models['DocumentType'], app.models['DocumentTypeField']
    if session.query(Type).first() is not None:
        return 0
    source, where = _read_file(), CATALOG
    if source is None:
        source, where = store.options(app)['types'], 'config.yaml dms.types'
    made = 0
    for code, spec in (source or {}).items():
        spec = spec if isinstance(spec, dict) else {}
        if not isinstance(code, str) or not _CODE.match(code):
            problems.append({'path': where, 'code': 'invalid_type',
                             'detail': _f('{code}: not a code', code=code)})
            continue
        row = Type(code=code, label=str(spec.get('label') or code)[:120], help=spec.get('help'))
        session.add(row)
        session.flush()
        made += 1
        seen = set()
        for n, field in enumerate(spec.get('fields') or [], 1):
            field = field if isinstance(field, dict) else {}
            fcode, kind = field.get('code'), field.get('kind') or 'String'
            if not isinstance(fcode, str) or not _CODE.match(fcode) or fcode in seen \
                    or kind not in KINDS or (kind == 'Choice' and not choice_list(field.get('choices'))):
                problems.append({'path': where, 'code': 'invalid_field',
                                 'detail': _f('{type}.{field}: not a valid field',
                                              type=code, field=fcode)})
                continue
            seen.add(fcode)
            session.add(Field(type_id=row.id, code=fcode, kind=kind, sequence=n * 10,
                              label=str(field.get('label') or fcode)[:120],
                              choices='\n'.join(choice_list(field.get('choices'))) or None))
    session.flush()
    return made


# ── The values in the envelopes ───────────────────────────────────────────────
#
# The envelope keeps `fields` flat, by code. The type says how to read the
# ones it declares; the others are kept as they are, unseen by the card.

def check_type(value: Any, current: Any = None) -> Optional[str]:
    """The type a document is given. With a catalog, one of its codes; a type
    the document already has stays, even if taken away since. Without a
    catalog, free text."""
    if value in (None, ''):
        return None
    value = str(value).strip()
    types = catalog()
    if not types or value == current or value in types:
        return value[:60]
    raise Invalid(_f('No document type {code}', code=value))


def _read(field: Dict[str, Any], value: Any) -> Any:
    """A value as its kind stores it, or ValueError saying why not."""
    kind = field['kind']
    if kind in ('String', 'Text'):
        return str(value).strip()
    if kind == 'Integer':
        if isinstance(value, bool):
            raise ValueError(_('not a whole number'))
        try:
            return int(str(value).strip())
        except ValueError:
            raise ValueError(_('not a whole number'))
    if kind == 'Decimal':
        if isinstance(value, bool):
            raise ValueError(_('not a number'))
        text = str(value).strip()
        if ',' in text and '.' not in text:
            text = text.replace(',', '.')
        try:
            return float(text)
        except ValueError:
            raise ValueError(_('not a number'))
    if kind == 'Date':
        if isinstance(value, datetime.date):
            return value if not isinstance(value, datetime.datetime) else value.date()
        try:
            return datetime.date.fromisoformat(str(value).strip()[:10])
        except ValueError:
            raise ValueError(_('not a date (yyyy-mm-dd)'))
    if kind == 'Boolean':
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in ('true', 'yes', '1'):
            return True
        if text in ('false', 'no', '0'):
            return False
        raise ValueError(_('not yes or no'))
    if kind == 'Choice':
        text = str(value).strip()
        if text not in field.get('choices', []):
            raise ValueError(_f('not one of: {values}', values=', '.join(field.get('choices', []))))
        return text
    return value


def clean_fields(type_code: Optional[str], values: Any) -> Dict[str, Any]:
    """The fields of a document as the envelope keeps them: the ones its type
    declares read by their kind, an empty one taken away; any other kept as
    it is. Every value that does not fit is said, by its label."""
    if values is None:
        return {}
    if not isinstance(values, dict):
        raise Invalid("'fields' is a mapping of codes and values")
    declared = {f['code']: f for f in (catalog().get(type_code) or {}).get('fields', [])}
    out, problems = {}, []
    for code, value in values.items():
        field = declared.get(code)
        if field is None:
            out[code] = value
            continue
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        try:
            out[code] = _read(field, value)
        except ValueError as e:
            problems.append(f"{field['label']}: {e}")
    if problems:
        raise Invalid('; '.join(problems))
    return out
