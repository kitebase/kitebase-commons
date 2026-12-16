"""The application the tests of crm_requests run on, built once: the plugin and what it
depends on, in a database of its own."""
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


@pytest.fixture(scope='session')
def app(tmp_path_factory):
    root = tmp_path_factory.mktemp('crm_requests')
    (root / 'config.yaml').write_text(yaml.safe_dump({
        'name': 'bench',
        'plugins': [{'path': str(COMMONS), 'include': ['crm_requests']}],
        'db_engine': f'sqlite:///{root / "bench.sqlite"}',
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
        yield db
    finally:
        os.chdir(cwd)


@pytest.fixture(autouse=True)
def clean(app):
    """Each test: partners 1 and 2, users 7 and 8, no request, no opportunity, no
    activity; no policy and nobody logged in."""
    with app.get_session() as s:
        for name in ('CrmRequest', 'ActivityLink', 'Activity', 'ActivityType', 'Opportunity', 'Stage',
                     'Pipeline', 'LostReason', 'Campaign', 'Partner', 'User'):
            s.query(app.models[name]).delete()
        s.add(app.models['Partner'](id=1, kind='organization', name='Riverside'))
        s.add(app.models['Partner'](id=2, kind='organization', name='Hillside'))
        for uid, name in ((7, 'Tester'), (8, 'Other')):
            s.add(app.models['User'](id=uid, username=name.lower(), name=name, password='x',
                                     email=f'{name.lower()}@example.com'))
        s.commit()
    yield
    access.GUARD.reset()
    kitebase.context.replace({})
