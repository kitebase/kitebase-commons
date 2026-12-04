"""The application the tests of taxes run on, with products and Italy, built once: the plugin and what it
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
from kitebase import seed

COMMONS = Path(__file__).resolve().parents[2]


@pytest.fixture(scope='session')
def app(tmp_path_factory):
    root = tmp_path_factory.mktemp('taxes')
    (root / 'config.yaml').write_text(yaml.safe_dump({
        'name': 'bench',
        'plugins': [{'path': str(COMMONS), 'include': ['taxes_products', 'taxes_it']}],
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
        for name in ('products/base', 'taxes_it/base'):
            lines, ok = seed.apply(db, seed.seed_files(db, name))
            assert ok, lines
        yield db
    finally:
        os.chdir(cwd)


@pytest.fixture(autouse=True)
def clean(app):
    """Each test starts with no product and no category; the units and the codes of the seed stay."""
    with app.get_session() as s:
        s.query(app.models['Product']).delete()
        s.query(app.models['ProductCategory']).update({'parent_id': None})
        s.query(app.models['ProductCategory']).delete()
        s.commit()
    yield
    kitebase.context.replace({})
