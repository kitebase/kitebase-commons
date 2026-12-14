"""The application the tests of the documents run on, built once: the DMS
alone (common, users, acl, dms), as an installation that uses only the
documents, and a policy plugin with a role for a restricted container."""
import importlib.util
import os
import sys
from pathlib import Path

import pytest
import yaml

import kitebase.context
import kitebase.plugins
import kitebase.source
import kitebase.utils
from kitebase import access

COMMONS = Path(__file__).resolve().parents[2]

POLICY = {'roles': {'board': {'label': 'Board', 'implies': ['dms.user'], 'grants': [
    {'Container.read': {'where': {'id': 'board'}}},
    {'Document.read': {'where': {'container_id': 'board'}}},
    {'Document.create': {'where': {'container_id': 'board'}}},
    {'Document.update': {'where': {'container_id': 'board'}}},
    {'Document.delete': {'where': {'container_id': 'board'}}},
    {'DocumentTag.read': {'where': {'documents.container_id': 'board'}}},
]}}}


# Records documents are linked to: a Case, through `dms.links` as a bridge
# declares it, counted on each row; a Memo, which documents do not reach. A
# Step follows its Case, and a Case its Client: a chain of `follow`.
CASES = {
    'Client': {'name': 'clients', 'display_field': 'name', 'dms.links': {},
               'columns': [{'name': 'id', 'type': 'ID'},
                           {'name': 'name', 'type': 'String', 'length': 60}]},
    'Case': {'name': 'cases', 'display_field': 'name',
             'dms.links': {'upload_to': 'accounts', 'roles': ['contract', 'invoice'],
                           'follow': ['client_id']},
             'columns': [{'name': 'id', 'type': 'ID'},
                         {'name': 'name', 'type': 'String', 'length': 60},
                         {'name': 'client_id', 'foreign_key': {'target': 'Client.id'}},
                         {'name': 'documents', 'type': 'Integer', 'virtual': True,
                          'editable': False}]},
    'Step': {'name': 'steps', 'display_field': 'name',
             'dms.links': {'follow': ['case_id']},
             'columns': [{'name': 'id', 'type': 'ID'},
                         {'name': 'name', 'type': 'String', 'length': 60},
                         {'name': 'case_id', 'foreign_key': {'target': 'Case.id'}}]},
    'Memo': {'name': 'memos', 'columns': [{'name': 'id', 'type': 'ID'}]},
}

CASE_COUNT = """
from sqlalchemy.ext.hybrid import hybrid_property
from dms import links


class Case:
    @hybrid_property
    def documents(self):
        return None

    @documents.expression
    def documents(cls):
        return links.count(cls, 'Case')
"""

# Who works on the cases without using the documents: the clerk changes them,
# the viewer reads them
POLICY['roles'].update({
    'clerk': {'label': 'Clerk', 'grants': ['Case.read', 'Case.update', 'Memo.read', 'Memo.update',
                                           'Step.read', 'Step.update', 'Client.read']},
    'viewer': {'label': 'Viewer', 'grants': ['Case.read']},
})


@pytest.fixture(scope='session')
def app(tmp_path_factory):
    root = tmp_path_factory.mktemp('dms')
    policy = root / 'plugins' / 'policy'
    policy.mkdir(parents=True)
    (policy / 'config.yaml').write_text(yaml.safe_dump(
        {'name': 'policy', 'depends_on': ['dms', 'acl']}), encoding='utf-8')
    (policy / 'acl.yaml').write_text(yaml.safe_dump(POLICY), encoding='utf-8')
    (policy / 'model.yaml').write_text(yaml.safe_dump({'tables': CASES}), encoding='utf-8')
    (policy / 'model.py').write_text(CASE_COUNT, encoding='utf-8')
    (root / 'config.yaml').write_text(yaml.safe_dump({
        'name': 'dmsbench',
        'plugins': [{'path': str(COMMONS), 'include': ['acl', 'dms']}, 'plugins'],
        'db_engine': f'sqlite:///{root / "bench.sqlite"}',
        'media': {'roots': {'dms': {'type': 'fs', 'path': 'media/dms'},
                            'scans': {'type': 'fs', 'path': 'media/scans'},
                            'invoices': {'type': 'fs', 'path': 'media/invoices'}},
                  'variants': {'thumb': {'fit': '96x96'}}},
        'dms': {'max_size': '1KB', 'proposed_tags': ['to-pay', 'Year/2026'],
                'types': {'invoice': {'label': 'Invoice', 'fields': [
                    {'code': 'number', 'label': 'Number'},
                    {'code': 'date', 'label': 'Date', 'kind': 'Date'},
                    {'code': 'amount', 'label': 'Amount', 'kind': 'Decimal'},
                    {'code': 'bad code', 'label': 'Bad'}]},
                    'memo': {'label': 'Memo'}, 'web': {'label': 'Web page'}},
                # Two folders into one container, the second with a type and a tag
                'inbound': {'scans': {'root': 'scans', 'container': 'accounts'},
                            'invoices': {'root': 'invoices', 'container': 'accounts',
                                         'type': 'invoice', 'tags': ['to-pay']}},
                'views': [
            {'id': 'notes', 'label': 'Notes', 'filter': {'kind': 'note'},
             'group_by': ['container_id']},
            {'id': 'all', 'label': 'Everything'}]},
    }), encoding='utf-8')

    cwd = os.getcwd()
    os.chdir(root)
    try:
        pm = kitebase.plugins.PluginsManager()
        pm.load_config('config.yaml')
        pm.load_plugins()
        db = kitebase.utils.get_app()
        db.calc_db(pm)
        kitebase.source.Generator(db).generate(filename='bench_model.py')
        spec = importlib.util.spec_from_file_location('bench_model', root / 'bench_model.py')
        model = importlib.util.module_from_spec(spec)
        sys.modules['bench_model'] = model
        spec.loader.exec_module(model)
        db.initialize_db(pm.config['db_engine'], model)
        db.media.set_signing_key('test')
        yield db
    finally:
        access.GUARD.reset()
        os.chdir(cwd)


@pytest.fixture(autouse=True)
def clean(app):
    """Each test: an empty disk and empty tables, nobody logged in. The guard of
    acl stays for the whole session: resetting it would open every door."""
    import shutil
    from dms import store
    disk = store.disk_of(app)
    if disk.root.exists():
        shutil.rmtree(disk.root)
    disk.root.mkdir(parents=True)
    store.text_index().discard()
    for root in ('scans', 'invoices'):
        folder = app.media.roots[root].provider.base
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
    with app.get_session() as s:
        s.query(app.models['DocumentLink']).delete()
        s.query(app.models['Step']).delete()
        s.query(app.models['Case']).delete()
        s.query(app.models['Client']).delete()
        s.query(app.models['DocumentTagLink']).delete()
        s.query(app.models['DocumentTag']).delete()
        s.query(app.models['Document']).delete()
        s.query(app.models['ContainerReader']).delete()
        s.query(app.models['DocumentTypeField']).delete()
        s.query(app.models['DocumentType']).delete()
        s.query(app.models['Container']).delete()
        s.query(app.models['User']).delete()
        s.commit()
    yield
    kitebase.context.replace({})


def pdf(lines):
    """A one-page PDF holding these lines as text, as a generated invoice does."""
    def text(value):
        return value.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
    stream = ['BT', '/F1 12 Tf', '72 760 Td']
    for line in lines:
        stream += [f'({text(line)}) Tj', '0 -24 Td']
    stream.append('ET')
    content = '\n'.join(stream).encode('latin-1')
    objects = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] '
        b'/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
        b'<< /Length %d >>\nstream\n' % len(content) + content + b'\nendstream',
    ]
    out = bytearray(b'%PDF-1.4\n')
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b'%d 0 obj\n' % number + body + b'\nendobj\n'
    xref = len(out)
    out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objects) + 1)
    for offset in offsets:
        out += b'%010d 00000 n \n' % offset
    out += b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objects) + 1, xref)
    return bytes(out)


@pytest.fixture
def make_pdf():
    return pdf
