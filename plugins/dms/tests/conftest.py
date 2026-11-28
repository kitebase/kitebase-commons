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


@pytest.fixture(scope='session')
def app(tmp_path_factory):
    root = tmp_path_factory.mktemp('dms')
    policy = root / 'plugins' / 'policy'
    policy.mkdir(parents=True)
    (policy / 'config.yaml').write_text(yaml.safe_dump(
        {'name': 'policy', 'depends_on': ['dms', 'acl']}), encoding='utf-8')
    (policy / 'acl.yaml').write_text(yaml.safe_dump(POLICY), encoding='utf-8')
    (root / 'config.yaml').write_text(yaml.safe_dump({
        'name': 'dmsbench',
        'plugins': [{'path': str(COMMONS), 'include': ['acl', 'dms']}, 'plugins'],
        'db_engine': f'sqlite:///{root / "bench.sqlite"}',
        'media': {'roots': {'dms': {'type': 'fs', 'path': 'media/dms'},
                            'scans': {'type': 'fs', 'path': 'media/scans'},
                            'invoices': {'type': 'fs', 'path': 'media/invoices'}}},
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
    for root in ('scans', 'invoices'):
        folder = app.media.roots[root].provider.base
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
    with app.get_session() as s:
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
