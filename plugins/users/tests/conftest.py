"""The application the tests of users run on, built once: the plugin and a bench
where a page is `Authored`."""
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

COMMONS = Path(__file__).resolve().parents[2]

BENCH_MODEL = {'tables': {
    'Page': {'name': 'pages', 'label': 'Page', 'mixins': ['Authored'], 'columns': [
        {'name': 'id', 'type': 'ID'}, {'name': 'title', 'type': 'String', 'length': 60}]},
}}


@pytest.fixture(scope='session')
def app(tmp_path_factory):
    root = tmp_path_factory.mktemp('users')
    bench = root / 'plugins' / 'bench'
    bench.mkdir(parents=True)
    (bench / 'config.yaml').write_text(yaml.safe_dump(
        {'name': 'bench', 'depends_on': ['users']}), encoding='utf-8')
    (bench / 'model.yaml').write_text(yaml.safe_dump(BENCH_MODEL), encoding='utf-8')
    (root / 'config.yaml').write_text(yaml.safe_dump({
        'name': 'bench',
        'plugins': [{'path': str(COMMONS), 'include': ['users']}, 'plugins'],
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
    """Each test: Ann (1) and Bob (2), no page, and nobody signed in."""
    m = app.models
    with app.get_session() as s:
        for name in ('Page', 'User'):
            s.query(m[name]).delete()
        s.add_all([m['User'](id=key, name=name, username=name.lower(), password='x',
                             email=f'{name.lower()}@example.com')
                   for key, name in ((1, 'Ann'), (2, 'Bob'))])
        s.commit()
    kitebase.context.replace({})
    yield
    kitebase.context.replace({})
