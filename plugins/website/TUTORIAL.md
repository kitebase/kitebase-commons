# A site, from nothing

Ada has a small paper shop, and a list of what is on its shelves. She wants a site, and she
does not want a second list to keep up to date. This is the whole reason for a site over
the data: what Ada changes in the admin is what her customers read, and what she does not
mean to show stays where it is.

You will build that site: its pages, what the shop sells, a form to write to Ada, a blog,
and at the end a folder of files you can put on any web host. By then you will also know
how to give a visitor the right to read something, which is the one idea that everything
else here rests on.

Each chapter adds one thing and leaves you with a site that works. You write YAML, and
twelve lines of Python for the form. Here you meet the pieces one at a time: what each is
for, all that it can do, and when this is not the right tool, is in the
[README](README.md).

## Before you start

You need the workstation of Kitebase's
[Getting Started](https://github.com/kitebase/kitebase/blob/main/docs/GETTING_STARTED.md),
chapter 1: the three repositories side by side, as `server`, `client` and `commons`,
and the environment that has the `kitebase` command. In `client`, `pnpm install` once:
the styles of the site are compiled with the Tailwind that is in there.

From the folder that holds the three, with that environment active:

```bash
kitebase new papershop --commons commons --server fastapi
cd papershop
deactivate        # the application has an environment of its own
uv sync
```

That is an application with a table, `Item`, and four things in it: a notebook, a
pencil, a stapler and some paper clips. They are what the shop sells.

## 1. A page

Three plugins of the commons go in `config.yaml`: `users`, which is there already, `acl`,
which decides who may see what, and `website`. Change the first `include`, and leave the
`path` as you find it:

```yaml
# config.yaml (change)
plugins:
  - path: ../commons/plugins
    include: [users, acl, website]
  - plugins
```

and say where things are: the site at the root, and the admin beside it, under
`/admin/`. The first replaces the `client:` that is there, the second is new:

```yaml
# config.yaml (change)
client:
  role: admin

website:
  base: ''
```

The site is a folder, `site/`. What every page shares is in `site.yaml`:

```yaml
# site/site.yaml
title: Paper Shop
footer: Paper Shop, 12 Example Street, Springfield
nav:
  - {label: Home, href: /}
```

and each page is a file in `pages/`:

```yaml
# site/pages/index.yaml
title: Paper Shop
content:
  - type: hero
    title: Paper, pencils and patience
    subtitle: A small shop, open since before the computers.

  - type: section
    content:
      - type: richtext
        text: |
          ## Come in
          We are at **12 Example Street**, every day but Sunday, from 9 to 19.
```

A page is a list of widgets, one under the other. Some hold others: a `section` is a
band as wide as the page, with its widgets in the middle.

`acl` adds something to the users, so the database wants to follow; then the styles are
compiled, and the site starts:

```bash
uv run kitebase db-sync
uv run kitebase run website-css
uv run server_fastapi.py
```

Open <http://localhost:8300/>. Change a word in the page and reload: a page is read
every time it is asked for, and so is `site.yaml`. The theme, a widget of yours, the files
of the plugin and `config.yaml` are read when the server starts: after a change there, stop
it with Ctrl+C and start it again.

## 2. A look

You have not chosen a colour, and you will not choose one in a page: that is the work
of the theme. Write yours:

```yaml
# site/themes/shop.yaml
extends: default
brand: "#7a2e3a"
accent: "#d9a441"
neutral: sand
fonts: {body: humanist, display: slab}
shape: soft
depth: flat
frame: {header: sticky, nav: underline, footer_tone: primary}
rhythm: {alternate: [surface, muted]}
defaults:
  hero: {align: left, tone: primary}
```

`brand` is your colour. The others follow from it: the text over it, the links, the
greys a little warm because you said `sand`. They are chosen so that a text can be read
on what is behind it, whatever your colour is.

Name it in `site.yaml`, and give the menu a second page:

```yaml
# site/site.yaml
title: Paper Shop
theme: shop
footer: Paper Shop, 12 Example Street, Springfield
nav:
  - {label: Home, href: /}
  - {label: The shop, href: /about}
```

```yaml
# site/pages/about.yaml
title: The shop
content:
  - type: section
    content:
      - type: richtext
        text: |
          # The shop
          It was a tobacconist's. Then Ada inherited it, and did not smoke.

      - type: accordion
        items:
          - {title: "Do you sharpen pencils?", text: "Yes, and while you wait."}
          - {title: "Can I order something you do not have?", text: "Try us. It takes a week."}

  - type: section
    content:
      - {type: cite, text: They found me the ink of a pen from 1974., author: A customer}
```

A question mark inside `{ }` wants the text in quotes: YAML gives it a meaning of its
own. If you forget, the page says so.

The two sections took a different background each, because the theme alternates them.
You wrote no colour, no font and no margin, and no page ever will.

```bash
uv run kitebase run website-css
```

and start the server again. `type: catalog` on a page shows every widget there is, with
its properties and an example. Icons are those of [Lucide](https://lucide.dev/icons), by
name.

## 3. What the shop sells

The four things in the table have a code, a name and a quantity. For the site they need
something to say, and a way to keep one off it. The whole file of the schema:

```yaml
# plugins/papershop/model.yaml
tables:

  Item:
    name: items
    label: "Item"
    columns:
      - name: id
        type: Integer
        primary_key: true
        autoincrement: true

      - name: code
        type: String
        length: 20
        unique: true
        nullable: false
        label: "Code"
        searchable: true

      - name: description
        type: String
        length: 200
        label: "Description"

      - name: quantity
        type: Integer
        default: 0
        nullable: false
        label: "Quantity"

      - name: story
        type: Text
        label: "Story"
        help: "What the site says of it."

      - name: published
        type: Boolean
        default: true
        nullable: false
        label: "On the site"
```

The page asks for them with a `list`: a query, and the widget each row becomes, with the
columns of the row in braces.

```yaml
# site/pages/items/index.yaml
title: What we sell
content:
  - type: section
    width: wide
    content:
      - type: richtext
        text: "# What we sell"
      - type: list
        query:
          table: Item
          select: [id, code, description]
          order_by: [description]
        item: {type: card, icon: pencil, title: "{description}", text: "Code {code}", href: "/items/{id}"}
        columns: 2
        empty: The shelves are empty.
```

```yaml
# site/site.yaml
title: Paper Shop
theme: shop
footer: Paper Shop, 12 Example Street, Springfield
nav:
  - {label: Home, href: /}
  - {label: What we sell, href: /items}
  - {label: The shop, href: /about}
```

```bash
uv run kitebase db-sync
```

Start the server again and open <http://localhost:8300/items>: **the shelves are empty**.
Nothing is broken. Whoever looks at the site without logging in has a role,
`website.visitor`, and that role may read nothing until you say what:

```yaml
# plugins/papershop/acl.yaml
roles:
  website.visitor:
    grants:
      - Item.read: { where: { published: true } }
```

Start the server once more, and they are there. Remember where you wrote the condition:
not in the page, but in the permission. Any page you will ever write about the items
shows the published ones only, even if you forget about it.

## 4. A page for each

The cards lead to `/items/1`, `/items/2`, which do not exist. You do not write four
pages: you write one, whose name is in brackets.

```yaml
# site/pages/items/[id].yaml
title: "{record.description}"
record:
  query:
    table: Item
    select: [id, code, description, story]
    filters: {conditions: [{id: "{path.id}"}]}

content:
  - type: section
    content:
      - type: panel
        icon: pencil
        content:
          - type: richtext
            text: |
              # {record.description}
              Code `{record.code}`

              {record.story}
          - {type: button, label: All we sell, href: /items, style: outline}
```

`{path.id}` is what stands in the address, `record` the row it finds, and
`{record.description}` a column of it. An item that is not there, or not published, is
a page that does not exist: try <http://localhost:8300/items/99>.

## 5. The admin

It is time to write those stories, and not in a file. Compile the admin, once:

```bash
uv run kitebase build-client
uv run server_fastapi.py
```

At <http://localhost:8300/admin/> log in as `admin`, `admin`. Under Masters, Items, open
the notebook with a double click, write a story (it is Markdown: `**bold**` works) and
save. Reload its page on the site. Then switch "On the site" off for the stapler, and look for it.

Nobody wrote that form either: it comes from the table.

## 6. Someone writes to you

A question from the site becomes a row of a table, which you read in the admin. Add the
table, in a file of its own:

```yaml
# plugins/papershop/questions.yaml
tables:
  Question:
    name: questions
    label: "Question"
    columns:
      - {name: id, type: Integer, primary_key: true, autoincrement: true}
      - {name: name, type: String, length: 80, nullable: false, label: "Name"}
      - {name: email, type: String, length: 120, nullable: false, label: "Email"}
      - {name: message, type: Text, nullable: false, label: "Message"}

menu_items:
  questions: { label: Questions, icon: mail, parent: masters, order: 30, action: stack_push, panel: question_list }
```

What writes the row is an endpoint, a function with a name and a permission:

```python
# plugins/papershop/questions.py
"""The questions that come from the site."""
import kitebase.utils
from kitebase.endpoints import endpoint


@endpoint('ask_the_shop', access='papershop.ask')
def ask_the_shop(data):
    """Keep a question: `name`, `email` and `message`. It answers nothing."""
    app = kitebase.utils.get_app()
    with app.get_session() as session:
        session.add(app.model.Question(**{k: data[k] for k in ('name', 'email', 'message')}))
        session.commit()
```

The visitor gets that permission, and still cannot read a single question:

```yaml
# plugins/papershop/acl.yaml
permissions:
  papershop.ask: { label: Ask a question from the site }

roles:
  website.visitor:
    grants:
      - Item.read: { where: { published: true } }
      - papershop.ask
```

The form is a file too. It is not in the page, because the server checks what arrives
against it, and takes nothing from the browser but the answers:

```yaml
# site/forms/question.yaml
fields:
  - row:
      - {name: name, label: Your name, required: true, max: 80}
      - {name: email, type: email, label: Email, required: true, max: 120}
  - {name: message, type: textarea, label: Your question, required: true}
button: Ask
done: Thank you, Ada answers by tomorrow.
fallback: This form needs JavaScript. Come by, or call.
endpoint: ask_the_shop
```

```yaml
# site/pages/ask.yaml
title: Ask
content:
  - type: section
    width: wide
    content:
      - type: panel
        icon: mail
        padding: airy
        content:
          - {type: form, form: question, title: Ask Ada}
```

There is a new table, so:

```bash
uv run kitebase db-sync
```

Start the server and write something at <http://localhost:8300/ask>. Then look in the
admin. There is no captcha to solve because the browser solved one for you while you
were typing.

With `mail:` in place of `endpoint:`, or beside it, the question arrives by email,
through the plugin `smtp`. If you keep a CRM, the plugin `crm_requests` does all of this
chapter but the form.

## 7. The same band on many pages

An invitation to write would be good at the end of every page. Write it once, as a
particle:

```yaml
# site/particles/ask.yaml
type: section
tone: accent
content:
  - type: richtext
    align: center
    text: |
      ## Looking for something else?
      If it is made of paper, we can find it.
  - {type: button, label: Ask Ada, href: /ask, align: center}
```

and include it where you want it. The home page, with the last things added to the
shelf and the band at its end:

```yaml
# site/pages/index.yaml
title: Paper Shop
content:
  - type: hero
    title: Paper, pencils and patience
    subtitle: A small shop, open since before the computers.
    cta: {label: What we sell, href: /items}

  - type: section
    width: wide
    content:
      - type: richtext
        text: "## Just arrived"
      - type: list
        query:
          table: Item
          select: [id, description]
          order_by: [[id, desc]]
          limit: 3
        item: {type: card, icon: sparkles, title: "{description}", href: "/items/{id}"}
        columns: 3

  - type: section
    content:
      - type: richtext
        text: |
          ## Come in
          We are at **12 Example Street**, every day but Sunday, from 9 to 19.

  - include: ask
```

```yaml
# site/site.yaml
title: Paper Shop
theme: shop
footer: Paper Shop, 12 Example Street, Springfield
nav:
  - {label: Home, href: /}
  - {label: What we sell, href: /items}
  - {label: The shop, href: /about}
  - {label: Ask, href: /ask}
```

## 8. A blog

Ada has things to say, and not all of them are about what is on the shelf. The plugin
`blog` keeps the posts as documents: each is a markdown file on disk, written in the
admin. Add it, and say where the documents are and where the site is read:

```yaml
# config.yaml (change)
plugins:
  - path: ../commons/plugins
    include: [users, acl, website, blog]
  - plugins

media:
  roots:
    dms: { type: fs, path: data/documents }

website:
  base: ''
  url: http://localhost:8300
```

It wants a place in the menu of the admin:

```yaml
# plugins/papershop/blog.yaml
menu_items:
  blog: { label: Blog, icon: newspaper, parent: masters, order: 40, action: stack_push, panel: blog_list }
```

and the visitor one permission more. It opens the posts that are out, and none of the
documents:

```yaml
# plugins/papershop/acl.yaml
permissions:
  papershop.ask: { label: Ask a question from the site }

roles:
  website.visitor:
    grants:
      - Item.read: { where: { published: true } }
      - papershop.ask
      - blog.read
```

There are new tables, and the admin has new screens, so it is compiled again:

```bash
uv run kitebase db-sync
uv run kitebase build-client
uv run server_fastapi.py
```

Write the first post, in the admin, under Masters, Blog. The commands are the buttons above
the list, and each says its name when you stop on it.

1. **New post** asks for a title, *How to sharpen a pencil*, and opens the text. Write a
   few lines and save.
2. Back in the list, **Add pictures** brings in a photograph, if you have one at hand.
3. With the post selected, **Publish** asks for the day, which is today, a summary and the
   cover, one of the pictures you added.

The day is all there is to it. A post without one is a draft, and one with a day to come
waits for it. The pictures you added can go in the text too, from a button of the editor.

Two pages show what is out, the list and the post, as you did with the
items:

```yaml
# site/pages/blog/index.yaml
title: Blog
description: What Ada knows about paper.
feed:
  from: {endpoint: blog_posts, params: {blog: blog}}
  item: {title: "{title}", href: "/blog/{slug}", text: "{summary}", date: "{published}"}
content:
  - type: section
    content:
      - type: richtext
        text: |
          # Blog
          What Ada knows about paper. [Follow it](/blog/feed.xml) with a reader of feeds.
      - type: list
        endpoint: blog_posts
        params: {blog: blog}
        item: {type: card, image: "{cover}", title: "{title}", text: "{published|date}\n\n{summary}", href: "/blog/{slug}", link: Read}
        page_size: 10
        empty: Nothing yet.
```

```yaml
# site/pages/blog/[slug].yaml
title: "{record.title}"
description: "{record.summary}"
image: "{record.cover}"
record:
  endpoint: blog_post
  params: {blog: blog, slug: "{path.slug}"}

content:
  - type: section
    content:
      - {type: richtext, text: "# {record.title}\n{record.published|date}"}
      - {type: image, src: "{record.cover}", ratio: wide}
      - {type: richtext, text: "{record.body}"}
      - {type: button, label: All the posts, href: /blog, style: outline}

  - include: ask
```

This time the rows do not come from a `query:` on a table but from an `endpoint:`, which
knows what is out. `{published|date}` writes the day as it is read in the language of the
site.

```yaml
# site/site.yaml
title: Paper Shop
theme: shop
footer: Paper Shop, 12 Example Street, Springfield
nav:
  - {label: Home, href: /}
  - {label: What we sell, href: /items}
  - {label: Blog, href: /blog}
  - {label: The shop, href: /about}
  - {label: Ask, href: /ask}
```

Open <http://localhost:8300/blog>. The address of the post came from its title, and it
stays the same if you change the title: someone may have kept it.

The feed and the picture that a social network shows beside a link are read from outside,
where `/blog` means nothing: that is what `url:` is for. Categories, posts on the same
subject and a second blog are in the README of the
[blog](../blog/README.md).

## 9. Out of here

You have two ways to publish it.

**The whole application**, on a server that runs Python: the site is alive, and what
changes in the admin changes on it at once. How to serve an application is in
[APPLICATION.md](https://github.com/kitebase/kitebase/blob/main/docs/APPLICATION.md).

**The site alone**, as files, on any host that serves a folder, while the application
stays on your computer. First say where the form is to be sent, since a file answers
nobody, and from which addresses:

```yaml
# config.yaml (change)
website:
  base: ''
  url: http://localhost:8300
  forms:
    url: http://localhost:8300
    origins: [http://localhost:8000, http://127.0.0.1:8000]
```

Start the server again, or it will refuse what comes from the new address. Then, in another
terminal:

```bash
uv run kitebase run website-export public
```

It went through the site like a reader, page after page, and wrote what it saw in
`public/`. To look at it as a web host would show it:

```bash
python3 -m http.server --directory public
```

and open <http://localhost:8000/>. The form still works, as long as the application is
running. A post with a day to come is not there: it appears with the first export after it. Export again after a change: only the files that differ are written.

Not every site has a domain to itself: a project on GitHub Pages, for one, is at
`https://ada.github.io/papershop/`. Say the address when you export, and the links follow,
those of the feed too:

```bash
uv run kitebase run website-export public/papershop --base https://ada.github.io/papershop
```

In the pages you go on writing `/items`. Only the copy that leaves says `/papershop/items/`,
so moving it elsewhere is another export. With the folder called like the path, as here, the
same `http.server` shows it, at <http://localhost:8000/papershop/>.

## Where to go from here

- **Pictures.** A column of type `Image` in the table, `image: "{photo}"` in the card.
  A site made of photographs wants its media declared: see the README of the data.
- **People who log in**, customers or members, each with their own pages: "Logging in".
- **Documents** from the archive, as downloads or as a gallery: the plugin
  [dms](../dms/README.md), which the blog brought with it.
- **A widget of your own**, two files in `site/widgets/`: "Writing one".

All of them are in the [README](README.md). And there is a finished site to read, the
one of the demo of these plugins: `demo/site`, with what it adds to the tables in
`demo/plugins/demo_site`.
