"""The application the tests of the blog run on, built once: the blog and what it
depends on, with the policy on and a role for its readers."""
import importlib.util
import os
import shutil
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


@pytest.fixture(scope='session')
def app(tmp_path_factory):
    root = tmp_path_factory.mktemp('blog')
    policy = root / 'plugins' / 'policy'
    policy.mkdir(parents=True)
    (policy / 'config.yaml').write_text(yaml.safe_dump(
        {'name': 'policy', 'depends_on': ['blog', 'acl']}), encoding='utf-8')
    (policy / 'acl.yaml').write_text(yaml.safe_dump(
        {'roles': {'reader': {'label': 'Reader', 'grants': ['blog.read']}}}), encoding='utf-8')
    (root / 'config.yaml').write_text(yaml.safe_dump({
        'name': 'bench',
        'plugins': [{'path': str(COMMONS), 'include': ['acl', 'blog']}, 'plugins'],
        'db_engine': f'sqlite:///{root / "bench.sqlite"}',
        'media': {'roots': {'dms': {'type': 'fs', 'path': 'media/dms'}},
                  'variants': {'medium': {'fit': '640x640'}}},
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
    from dms import store
    disk = store.disk_of(app)
    shutil.rmtree(disk.root, ignore_errors=True)
    disk.root.mkdir(parents=True)
    store.text_index().discard()
    with app.get_session() as s:
        for name in ('DocumentLink', 'DocumentTagLink', 'DocumentTag', 'Document',
                     'ContainerReader', 'Container', 'User'):
            s.query(app.models[name]).delete()
        s.add(app.models['User'](id=1, username='ada', name='Ada', password='x',
                                 email='ada@example.com'))
        s.commit()
    yield
    kitebase.context.replace({})
