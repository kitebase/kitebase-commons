"""TUTORIAL.md, followed to the letter: its files, its commands, what it promises.

Every fenced block that opens with `# <path>` is a file to write, and one marked
`(change)` is merged into the one that is there. Each chapter runs in a process of its
own, as whoever reads it starts the server again.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from kitebase.scaffold import create_app

TUTORIAL = Path(__file__).resolve().parents[1] / 'TUTORIAL.md'
COMMONS = TUTORIAL.parents[2]
sys.path.insert(0, str(COMMONS / 'plugins'))
FENCE = re.compile(r'^```(?:yaml|python)\n# (\S+)( \(change\))?\n(.*?)^```$', re.M | re.S)

# What a chapter asks of the application it left: reads addresses, writes JSON.
LOOK = '''
import json, sys
sys.path.insert(0, '.')
import kite
app, plugins, model = kite.setup_db(create_all=False)
kite.seed(app, model)
import server_flask
client = server_flask.app.test_client()
out = {}
for address in json.loads(sys.argv[1]):
    answer = client.get(address)
    out[address] = [answer.status_code, answer.get_data(as_text=True)]
print('LOOKED' + json.dumps(out))
'''


# What the reader does in the admin at chapter 8, through the endpoints it calls.
POST = '''
import sys
sys.path.insert(0, '.')
import kite
app, plugins, model = kite.setup_db(create_all=False)
kite.seed(app, model)
import server_flask      # it signs the addresses of the files
import kitebase.context
from kitebase.media import UploadedFile

def ask(op, **data):
    answer = app.call(op, data)
    assert answer['status'] == 'success', answer
    return answer['data']

with app.get_session() as session:
    admin = session.query(model.User).filter_by(username='admin').one().id
with kitebase.context.use({'id': admin, 'username': 'admin', 'is_admin': True}):
    for title, body in (('How to sharpen a pencil', 'Turn the **pencil**, not the knife.'), ('A draft', 'Not yet.')):
        step = ask('blog_new', kind='note')
        ask(step['then']['op'], **step['then']['params'], title=title, body=body)
    with app.get_session() as session:
        row = session.query(model.Document).filter_by(title='How to sharpen a pencil').one().id
    step = ask('blog_publish', id=row)
    ask(step['then']['op'], **step['then']['params'], **step['values'])
'''


def chapters():
    """The text of each numbered chapter, by its number."""
    parts = re.split(r'^## (\d+)\. .*$', TUTORIAL.read_text(encoding='utf-8'), flags=re.M)
    return {int(n): text for n, text in zip(parts[1::2], parts[2::2])}


class Reader:
    """Someone with the tutorial open and an application on their disk."""

    def __init__(self, root):
        self.root = root

    def write(self, text):
        for path, change, body in FENCE.findall(text):
            target = self.root / path
            if change:
                new = yaml.safe_load(body)
                for entry in new.get('plugins', []):
                    if isinstance(entry, dict):     # the reader's commons are beside papershop
                        entry['path'] = str(COMMONS / 'plugins')
                body = yaml.safe_dump({**yaml.safe_load(target.read_text(encoding='utf-8')), **new},
                                      sort_keys=False)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body, encoding='utf-8')

    def run(self, *args):
        done = subprocess.run([sys.executable, *args], cwd=self.root, capture_output=True,
                              text=True, encoding='utf-8')
        assert done.returncode == 0, done.stdout + done.stderr
        return done.stdout

    def sync(self):
        self.run('kite.py', 'db-sync')

    def look(self, *addresses):
        out = self.run('-c', LOOK, json.dumps(addresses))
        return json.loads(out.split('LOOKED', 1)[1])


@pytest.fixture
def reader(tmp_path):
    return Reader(create_app('papershop', tmp_path / 'papershop', commons=COMMONS))


def test_the_tutorial_works_chapter_by_chapter(reader):
    text = chapters()

    reader.write(text[1])
    reader.sync()
    status, home = reader.look('/')['/']
    assert status == 200 and 'Paper, pencils and patience' in home and 'Come in' in home

    reader.write(text[2])
    status, about = reader.look('/about')['/about']
    assert status == 200 and 'did not smoke' in about and 'Do you sharpen pencils?' in about

    # Chapter 3 shows the empty shelves before the permission that fills them.
    files = text[3].split('# plugins/papershop/acl.yaml')
    reader.write(files[0] + '```')
    reader.sync()
    assert 'The shelves are empty.' in reader.look('/items')['/items'][1]
    reader.write(text[3])
    items = reader.look('/items')['/items'][1]
    assert 'The shelves are empty.' not in items
    assert items.count('href="/items/') == 4

    reader.write(text[4])
    pages = reader.look('/items/1', '/items/99')
    assert pages['/items/1'][0] == 200 and 'Notebook, squared' in pages['/items/1'][1]
    assert pages['/items/99'][0] == 404

    reader.write(text[6])
    reader.sync()
    status, ask = reader.look('/ask')['/ask']
    assert status == 200 and 'Ask Ada' in ask and 'name="email"' in ask

    reader.write(text[7])
    status, home = reader.look('/')['/']
    assert status == 200 and 'Just arrived' in home and 'Looking for something else?' in home

    reader.write(text[8])
    reader.sync()
    reader.run('-c', POST)
    pages = reader.look('/blog', '/blog/how-to-sharpen-a-pencil', '/blog/feed.xml', '/blog/a-draft')
    assert [p[0] for p in pages.values()] == [200, 200, 200, 404]
    assert 'How to sharpen a pencil' in pages['/blog'][1] and 'A draft' not in pages['/blog'][1]
    post = pages['/blog/how-to-sharpen-a-pencil'][1]
    assert 'Turn the <strong>pencil</strong>' in post and 'Looking for something else?' in post
    assert '<link>http://localhost:8300/blog/how-to-sharpen-a-pencil</link>' in pages['/blog/feed.xml'][1]

    reader.write(text[9])
    # In place of `website-css`, which wants Tailwind on the machine.
    styles = reader.root / 'site/assets/site.css'
    styles.parent.mkdir(parents=True, exist_ok=True)
    styles.write_text('body {}', encoding='utf-8')
    reader.run('kite.py', 'run', 'website-export', 'public')
    public = reader.root / 'public'
    written = {p.relative_to(public).as_posix() for p in public.rglob('*.html')}
    assert {'index.html', 'about/index.html', 'ask/index.html', 'items/1/index.html',
            'blog/how-to-sharpen-a-pencil/index.html'} <= written
    assert 'http://localhost:8300' in (public / 'ask/index.html').read_text(encoding='utf-8')

    folder, base = re.search(r'website-export (\S+) --base (\S+)', text[9]).groups()
    reader.run('kite.py', 'run', 'website-export', folder, '--base', base)
    home = (reader.root / folder / 'index.html').read_text(encoding='utf-8')
    inside = re.findall(r'(?:href|src)="(/[^"#]*)', home)
    assert '/papershop/items/' in inside
    for address in inside:
        target = reader.root / 'public' / address.lstrip('/')
        assert target.is_file() or (target / 'index.html').is_file(), address
    feed = (reader.root / folder / 'blog/feed.xml').read_text(encoding='utf-8')
    assert f'<link>{base}/blog/how-to-sharpen-a-pencil/</link>' in feed


def test_the_question_of_chapter_six_becomes_a_row(reader):
    text = chapters()
    for n in (1, 3, 6):
        reader.write(text[n])
    reader.sync()
    out = reader.run('-c', '''
import hashlib, sys
sys.path.insert(0, '.')
import kite, server_flask
client = server_flask.app.test_client()
proof = client.get('/_form/question').get_json()
number = next(n for n in range(proof['range'])
              if hashlib.sha256(f"{proof['salt']}{n}".encode()).hexdigest() == proof['hash'])
answer = client.post('/_form/question', headers={'Origin': 'http://localhost'}, data={
    'name': 'Ann', 'email': 'ann@example.com', 'message': 'Ink?',
    'token': proof['token'], 'number': number})
print(answer.get_json())
app = server_flask.kitebase_app
with app.get_session() as session:
    print('KEPT', [(q.name, q.message) for q in session.query(app.model.Question)])
''')
    assert 'Thank you, Ada answers by tomorrow.' in out
    assert "KEPT [('Ann', 'Ink?')]" in out


def test_the_commands_it_names_exist():
    import website.css      # noqa: F401  registers its command
    import website.export   # noqa: F401
    from kitebase.cli import make_parser
    from kitebase.commands import _COMMANDS

    text = TUTORIAL.read_text(encoding='utf-8')
    for name in re.findall(r'^(?:uv run )?kitebase (\S+)', text, flags=re.M):
        assert name in make_parser().commands.choices
    for name in re.findall(r'kitebase run (\S+)', text):
        assert name in _COMMANDS
