# website

Most businesses keep their data in one place and their website in another, and someone
copies from the first to the second. The price changes, the site does not.

Here the site is a window on the data the application already has. What you change in the
admin is on the page at the next reload, and a visitor sees only what you decided a
visitor may see.

The same site can leave as a folder of files, for any host that serves one. Then kitebase
is where you write, on your own computer if you like: an admin for the data, an archive
for the texts and the pictures, and a command that turns them into a static site. **Its
forms go on working**: the page is a file, and what a visitor sends still reaches your
table, your mailbox or your CRM, through a kitebase that answers for it.

It is simple, and simplicity has a price, which is choice. A page is made of the widgets
there are, and a theme decides how they look in a few lines; nobody moves a margin or picks
a colour for one title. What you get for it is a site that is quick to write, stays
coherent as it grows, and changes its look in one place.

**New to it?** The [tutorial](TUTORIAL.md) builds a site from an empty folder, a step at a
time. This page is for looking things up.

Who works in the admin finds in its guide [what a site beside it means](help/en/about.md) for
them: that what they write can be read outside.

## What you get

- **One system.** There is nothing to synchronise: a product, an event, a post is written
  once, in the admin, and the pages read it.
- **The permissions are the same ones.** With the plugin `acl`, a visitor is a role like
  any other, and it may read nothing until you say what. A page cannot show by mistake what
  was never granted.
- **Pages are text files.** They go in git, they are reviewed, they are carried from one
  customer to the next. A page is a list of widgets in YAML and holds no style.
- **An archive behind it.** With the plugin [dms](../dms/README.md) the documents and the
  photographs of the application become downloads and galleries, and with
  [blog](../blog/README.md) its notes become posts.
- **It grows without changing tool.** It can start as three pages and become a catalogue,
  a form that writes into the [CRM](../crm_requests/README.md), an area where customers
  find what is theirs. Or the other way round: an application that has run inside an office
  for years gets a public face.
- **It talks to the data, not only about it.** A widget can ask an endpoint for its
  figures, so a page after a login may be a small dashboard. There are no ready-made charts
  yet: the widget is yours to write, [two files](#writing-one).
- **It keeps to itself.** A visitor who does not log in gets no cookie, and the fonts, the
  icons and the check on the forms come from no third party.

## What is in it

- **Pages**: some twenty widgets, pages that extend others, pieces shared between pages, one
  file for the page of every record, menus, text in markdown.
- **Data**: queries and endpoints, lists that turn their pages, images in the size they are
  shown.
- **Forms**: fields checked by the server, delivery to an endpoint or by mail, and no puzzle
  for the visitor, whose browser does a small computation instead.
- **People**: a login for customers or members, kept apart from the staff, and pages that
  only some may see.
- **Look**: themes computed from a brand colour, readable whatever it is, light or dark, for
  a phone and for a wide screen; icons included.
- **Out in the world**: the export as static files, with its forms; feeds; the picture and
  the text a social network shows beside a link; sitemap and structured data for the search
  engines.
- **Extending it**: widgets, themes and templates of your own, beside the pages or in a
  plugin.

## When it is not for you

There is no visual editor: whoever edits the data uses the admin, whoever builds the pages
writes YAML. There is no cart and no payment, and the themes are few, with no market of them
to choose from. If a site has to look like nothing else, its templates are there to be
rewritten, but that is work.

## A first look

A page is a tree of widgets, rendered by the server:

```yaml
# site/pages/index.yaml
title: Town library
content:
  - type: hero
    title: Town library
    image: /_assets/front.jpg
    cta: {label: Events, href: /events}
  - type: section
    content:
      - type: list
        query: {table: Book, select: [id, title, cover], order_by: [title]}
        variants: {cover: thumb}
        item: {type: card, image: "{cover}", title: "{title}", href: "/books/{id}"}
        columns: 3
        page_size: 6
```

## Setting it up

```yaml
# config.yaml of the application
website:
  base: /site        # where the site is mounted; '' at the root, with the client under
                     # /admin/ (client: role: admin)
  folder: site       # relative to config.yaml
```

```
site/
  site.yaml          title, icon, theme, lang, words, schema_org, nav, footer, footer_links, aside, langs
  pages/             one file per page
  particles/         pieces shared by the pages
  assets/            files served as they are, under /_assets/
  forms/             what the forms of the site ask, and whom they go to
  widgets/ themes/ templates/ icons/ theme.css     optional, the site's own
```

The menu, in `site.yaml`: an item is `{label, href}` or `{label, children}`;
`footer_links` is written the same way.

`logo: /_assets/logo.svg` is a picture beside the title in the header, at its own size up to
36 pixels tall: it has to read on the header's own fill (`header_tone`).

`icon: /_assets/favicon.svg` is the picture in the tab of the browser, an SVG or a PNG of
yours; without it there is the one of kitebase.

The words a site says by itself, as Next under a list or what is wrong in a form, are in the
`lang` of the page: English, Italian, German, French and Spanish. For another language, or
another word, `words: {Next: Further}` in `site.yaml`; they are all in `words.py`.

**The CSS** holds the classes of every widget of the application. It is compiled
into `<folder>/assets/site.css` with the `tailwindcss` program: the one
`KITEBASE_TAILWIND` names, the one on the PATH (the standalone binary is enough), or
that of the kitebase client beside the application or beside kitebase.

```bash
uv run kitebase run website-css
```

A page is read at every request. Widget schemas and themes are read when the
server starts; a new class or a changed theme also wants the CSS compiled.

## A page

| key | |
|---|---|
| `title`, `description`, `lang` | the head of the page |
| `content`, `aside` | widgets, and those beside them; `aside: []` drops the site's |
| `extends` | a page this one starts from: mappings merge, lists are replaced |
| `theme` | another theme for this page |
| `frame` | `landing` is drawn by `_page_landing.html` |
| `access` | who may see it |
| `record` | the record the page shows |
| `image`, `feed` | what is shown beside a link to it, what is new in it ([Read from outside](#read-from-outside)) |
| `search`, `schema_org` | `false` keeps it out of the searches; what it is about, for the engines ([Being found](#being-found)) |

`include: cta` puts a particle where it stands, `with:` merges over it;
`disabled: true` leaves a widget out. `id:` on a widget is the target of
`href: "/about#hours"`.

`pages/books/[id].yaml` answers `books/42`, with `{path.id}` = 42. Its `record:`
is a source, whose first row fills `{record.title}`; no row is a 404.

A mistake in a page is an error that names the field; a variant or a property
that does not exist is a warning in the log, and the page goes on without it.

## The widgets

`type: catalog` on a page draws them all, with their properties and an example,
from their schemas. Layout: `section`, `bento`, `panel`, `backdrop`, `tabs`.
Content: `hero`, `richtext`, `button`, `card`, `cite`, `image`, `gallery`, `video`,
`carousel`, `accordion`, `list`, `line`. And `form` and `login`.

A `panel` with an `image` or an `icon` puts it beside any content: a form next to a
picture is a `form` inside a `panel`.

Markdown takes no HTML: a text may come from whoever writes in the admin. An image alone in
its paragraph is a figure, and its title is the caption: `![A desk](/_assets/desk.jpg "Ours")`.

### The icons

`icon: truck` is the icon of that name in [Lucide](https://lucide.dev/icons), which
comes with the plugin and is the set the admin's menus use. A name that is not there
is an error that says which ones look like it, and `type: icons` on a page searches
them.

Another library goes by its prefix, `icon: bi:truck`, once its file is in the
`icons/` folder of the site. Iconify publishes them all in one format
([icon-sets](https://github.com/iconify/icon-sets/tree/master/json)), one file each:

```bash
curl -L -o site/icons/bi.json https://raw.githubusercontent.com/iconify/icon-sets/master/json/bi.json
```

For a few icons, or for your own logo, a file is enough: `site/icons/our-logo.svg` is
`icon: our-logo`. A page carries only the drawings it shows, whatever the sets weigh.
Mind the licence of each set. Lucide itself is updated the same way, over
`icons/lucide.json`.

### Writing one

Two files in the `widgets/` folder of any plugin, or of the site:

```yaml
# notice.yaml
name: Notice
category: content
description: A line that asks to be read.
properties:
  - {name: text, type: markdown, required: true}
  - {use: tone, default: accent}        # shared, from _properties.yaml
  - name: size
    type: select
    default: normal
    options: {normal: p-4, large: p-8}  # what the template finds in v.size
example: {type: notice, text: "Closed on **Monday**."}
```

```html
<!-- notice.html -->
<div class="rounded-soft {{ v.tone }} {{ v.size }}">{{ md(w.text) }}</div>
```

A template gets `w`, the checked values, and `v`, what its variants map to; with
`md()`, `url()`, `icon()`, `render()` for the children and `compose()` to build
on another widget. `notice.js` beside them is loaded by the pages that use it:
the HTML has to read without it. A schema may also say `endpoint:`, asked with
the properties of the widget, whose answer is `d`; `band: solid` or `filled`,
when the widget fills the width of the page, with `w.rhythm` among its classes;
`viewer: true`, when what it shows depends on who is looking, which an export
leaves out.

**A widget names roles, never a look**: `role-heading`, `bg-surface`,
`shadow-raised`, `rounded-soft`. `style=` only carries a value into a CSS
variable. Pages have neither `class` nor `style`: a look that is missing is a
token, a variant or a widget.

**Include the plugin `acl`.** Without it there is no access control and the pages read
every row they ask for, whoever is looking; `kitebase check` says so.

## The data

A source is `query:`, in the syntax of the querybuilder (with `variants:` for its
images), or `endpoint:` with `params:`. It goes through the dispatcher as whoever
is looking: the roles and the record rules are those of the application.

`list` draws a widget for each row. `{published|date}` writes a date as it is read in the
`lang` of the page. A list that takes little room has a `line` for each row, and one that
may hold nothing has a `title` and `empty: ""`, so that with no row nothing is there:

```yaml
- type: list
  title: Lately
  query: {table: Event, select: [id, title, day], order_by: [[day, desc]], limit: 5}
  item: {type: line, note: "{day|date}", title: "{title}", href: "/events/{id}"}
  empty: ""
```

`flow: inline` puts the items one beside the other, each as wide as it is: small buttons
(`{type: button, size: small}`), the tags of a record. Any property may come from a source:

```yaml
- type: gallery
  images:
    from: {endpoint: dms_documents, params: {container: site, tag: Events, kind: file}}
    item: {src: "{url}", caption: "{title}"}
- type: card
  image: {from: {...}, item: "{url}"}       # the first row; with none, not written
```

What the visitor may not read shows as empty, with a line in the log. A visitor
who has not logged in holds the role `website.visitor`, which grants nothing
until the application redeclares it in its `acl.yaml`:

```yaml
roles:
  website.visitor:
    label: Site visitor
    client: false
    grants: [Book.read]
```

## Read from outside

Who shows a link to the site, or follows it without opening it, wants whole addresses. The
application says where the public reads it:

```yaml
website:
  url: https://example.com
```

**The picture beside a link.** Every page says its title and its description to the social
networks (Open Graph). With `image:` on the page it says a picture too, `image:
"{record.cover}"` on the page of a record; the `image:` of `site.yaml` stands for the pages
without one.

**A feed**, for the readers of feeds, is on the page whose news it holds, and is served
beside it, `news/feed.xml`:

```yaml
# site/pages/news.yaml
feed:
  from: {query: {table: News, select: [id, title, summary, day], order_by: [[day, desc]]}}
  item: {title: "{title}", href: "/news/{id}", text: "{summary}", date: "{day}"}
  limit: 20
```

The page names it in its head, where the readers look for it; browsers show nothing, so a
link in the text helps. Without `url:` there is no feed, and the log says so.

## Being found

The pages leave the server complete, light and with one address each, which is most of what
a search engine asks. With `website: url:` the rest comes by itself:

- **`sitemap.xml`** lists the pages a visitor may see, the one of every record included: the
  site follows its own links, as the export does. A live site does it once a day.
- **`robots.txt`** opens every page and says where the list is, when the site is at the root
  of its domain. A `robots.txt` in the folder of the site takes its place.
- **The canonical address** is in the head of every page, whatever the link that led there.
- **The title** is followed by the one of the site: `News - Town library`.

The pages with `access:`, and the login, ask not to be found; so does any page that says
`search: false`.

What a page is about can be said in the words of [schema.org](https://schema.org), which the
engines use to show an article with its day or a shop with its hours:

```yaml
# site/pages/news/[id].yaml
description: "{record.summary}"
schema_org:
  type: Article
  headline: "{record.title}"
  image: "{record.photo}"
  datePublished: "{record.day}"
  author: {type: Person, name: "{record.author}"}
```

What is empty is left out, and the addresses are made whole. The `schema_org:` of `site.yaml`
is about who the site belongs to, and stands on the home page. The home also says that the
site is a `WebSite` by its `title`, the name the engines show above its results; a `WebSite`
in `schema_org:` takes its place. Say only what the page shows:
the rest is taken for a trick, and the site pays for it.

The words are those of schema.org, where every type has its page with its fields
(`https://schema.org/Book`). The ones a site uses most:

| Where | Type | For |
|---|---|---|
| `site.yaml` | `Organization`, `LocalBusiness` and its kinds (`Store`, `Library`, `Restaurant`...) | a company, a shop with its address and hours |
| `site.yaml` | `Person`, with `sameAs:` its profiles elsewhere | the site of somebody |
| a page | `Article`, `BlogPosting`, `NewsArticle` | a text with its day and author |
| a page | `Product`, `Book`, `SoftwareApplication` | a thing for sale or to download |
| a page | `Event` | a day, a place, a programme |
| a page | `FAQPage`, `HowTo` | questions and answers, the steps of a task |
| a page | `ProfilePage`, `AboutPage`, `ContactPage` | what kind of page it is |

Google shows a richer result only for some of them, and only with the fields it asks
for (https://developers.google.com/search/docs/appearance/structured-data/search-gallery);
the others still say what the page is about. The site of devtest has a `Library` in
`site.yaml` and a `Book` in `pages/books/[id].yaml`.

The export says what it would be good to write: the pages without a `description:` or without
a main heading (`# ...` in a text, or a `hero`), and those with the same title.

### Reading the texts again

A page has three questions to answer, and each has who answers it. *Did I say what I meant to?*
is what this command looks at. *Did I say it well?* is for a reader, a person or an AI. *Does
anybody look for it?* only a search engine knows (Google Search Console).

```bash
uv run kitebase run website-review                 # --site bakery, where there are many
```

It draws the site as the export does and writes nothing; the export says only how many pieces
of advice there are, and is never stopped by one. The page says what it is about, in the words
somebody would type to find it:

```yaml
title: Paper by weight and size
keyphrase: writing paper
```

`keyphrase:` is for this command only and is not in the page the public reads. Its words have
to be together, in any order, in the title, the description, the main heading and the first
paragraph. A plural is found, a synonym is not, and words of one or two letters are not asked
for. Two or three words are enough, others for each page. Where they would sound forced, leave
the text as it is.

The rest are limits, for the site in `site.yaml` and for a page over them:

```yaml
review:
  sentence: 25        # words in a sentence, 30 by default
  paragraph: false    # not looked at
```

| | Says when | By default |
|---|---|---|
| `title`, `description` | a search would cut them, in characters | 65, 160 |
| `sentence`, `paragraph` | they are longer, in words | 30, 120 |
| `section` | there are more words with no heading between them | 300 |
| `words` | the page has fewer | off; 100 with `true` |
| `images` | a picture has no alternative text | on |
| `keyphrase` | the key phrase is missing somewhere | on |

`review: false` on a page leaves it alone, as a list of versions wants. The pages kept out of
the search engines are not read.

There is no score to reach. A page that answers a question somebody has, with a title that
says which, does more than any of this.

## Logging in

```yaml
website:
  login:
    table: Member              # the people of the site, not the staff
    prefix: member             # they read as member:<username>
    roles: [shop.member]
    context: {member_id: id}   # columns the record rules may need
    days: 14
    secure: true               # behind HTTPS
```

The browser keeps a signed cookie, never a token for the API, and the row is read
again at every request. `username_field`, `password_field` and `active_field`
name other columns. The page `login` comes with the plugin.

`access:` on a page, a widget or an item of the menu is a permission
(`Loan.read`), `$user` or `$anonymous`. A page refused to a visitor asks to log
in; refused to a member, it does not exist.

Nothing limits the attempts at a password yet: put a limit in the proxy.

## Forms

A form is a file of the site, and a page names it: `{type: form, form: contact}`.

```yaml
# site/forms/contact.yaml
fields:
  - {name: name, label: Your name, required: true}
  - {name: email, type: email, label: Email, required: true}
  - row:                                       # side by side where there is room
      - {name: zip, label: ZIP, width: 1, max: 10}
      - {name: city, label: City, width: 3}
  - {name: message, type: textarea, label: Message, required: true}
button: Send
done: Thank you, we will write back within two days.
fallback: Write to info@example.com instead.   # for who has no JavaScript
mail: {account: office, to: info@example.com, subject: "From the site: {name}", reply_to: email}
```

A field is `text`, `email`, `tel`, `number`, `date`, `textarea`, `select` (with
`options:`) or `checkbox`, with `required`, `max` (200 characters, 5000 for a
textarea), `help`, `placeholder` and `autocomplete`. `messages:` says what is wrong
in the words of the site; the names are `MESSAGES` in `forms.py`.

`params:` are fixed values for the endpoint, beside the fields: the browser neither
sees nor changes them. With the CRM, `endpoint: crm_request_send` and `params:
{campaign: Website}` put what is sent among its requests (the plugin `crm_requests`).

What is sent goes to `mail:`, through an account of the `smtp` plugin, whose log
keeps the message even when it does not leave; or to `endpoint:`, called with the
fields as whoever is looking, so `website.visitor` has to be granted it; or to the
endpoint first and then the mail. An endpoint that answers 400 is telling the
person something, and its message shows.

What stands between the form and a robot: the page it comes from, a field no person
sees, the length of the fields, and a computation the browser does on its own, good
once and for an hour. No third party, no cookie. What a stranger writes reaches the
message as text, never as HTML or markdown.

Someone who writes a program for your site alone can still send you many messages,
to you and to nobody else. A limit for each address belongs in the proxy, which
knows it:

```nginx
limit_req_zone $binary_remote_addr zone=forms:1m rate=10r/m;
location /site/_form/ { limit_req zone=forms burst=10; proxy_pass http://127.0.0.1:8300; }
```

**An exported site** sends its forms to the server that can answer them:

```yaml
website:
  forms:
    url: https://app.example.com/site          # this site, as the browser reaches it
    origins: [https://www.example.com]         # where the exported one is served
```

When the proxy of the site can pass a path to that server, `url: /site` is enough: the
form is sent to the host the page is on, and there are no origins to list. The proxy
keeps the `Host` and passes `/site/_form/` alone, as above.

To try it, export, and serve the folder with `python3 -m http.server`: the page is on
`http://localhost:8000`, to be listed among the origins as the browser shows it:
`http://127.0.0.1:8000` is another one. What is refused is in the log of the server,
with the origin it came from.

## Themes

`theme: gazette` in `site.yaml`, or on a page. A theme is a file in the `themes/`
folder of a plugin or of the site, whose own come first:

```yaml
# site/themes/mine.yaml
extends: default
brand: "#0f766e"
fonts: {body: humanist, display: slab}
shape: soft            # sharp | soft | round
depth: flat            # flat | soft | strong
density: airy          # compact | normal | airy
width: normal          # narrow | normal | wide | full
frame: {header: side, header_tone: muted}
rhythm: {alternate: [surface, muted], join: merge, edge: wave}
defaults: {hero: {align: left}}
```

Palette, sizes, spaces, corners and shadows are computed from these; a text too
close to its background is a warning when the CSS is compiled. Every key is
listed at the top of `themes.py`, the choices of the frame in
`templates/_frame.yaml`.

- `frame`: where the header stays (`top`, `sticky`, `overlay` on the image of the
  hero, `side`), how the menu looks and opens on a phone, the footer;
- `rhythm`: the tones that follow one another, what happens between two bands of
  one tone (`merge`, `space`, `line`) and where the tone changes (`straight`,
  `slant`, `wave`);
- `defaults`: the variant a widget takes when the page names none.

The fonts are those on the reader's machine. Another one is an `@font-face` in
the site's `theme.css`, and its name under `fonts:`.

A site that wants another structure writes its `templates/_page.html`, which can
extend `website/_page.html` and rewrite the blocks `head`, `header`, `main` and
`footer`.

## More than one language

The main language is at the root of `pages/`, each other one in a folder with its code, and a
page has the same file name in all of them:

```
pages/bread.yaml        ->  /bread
pages/it/bread.yaml     ->  /it/bread
```

`langs:` in `site.yaml` says which they are, and for each what changes of the file itself:

```yaml
title: Bakery
lang: en
nav:
  - {label: Our bread, href: /bread}
langs:
  it:
    title: Forno
    nav:
      - {label: Il pane, href: /it/bread}
```

Any key can be there: `nav`, `footer`, `footer_links`, `aside`, `words`; what is not is the
one of the site. The links are written whole, with their `/it/`.

The header then leads to the same page in the other language or, when it is not there, to the
nearest one above it. The search engines are told which pages are the same one (`hreflang`),
which wants the `url:` of the site. A form says what is wrong in the language of its page; its
labels are its own, so a language has its own file in `forms/`. Nobody is sent to a language
by that of their browser, and the addresses are not translated.

## Exporting it

The site as a folder of files, for any static host:

```bash
uv run kitebase run website-export public                  # served where `website: url:` says, or at a root
uv run kitebase run website-export public --base /library  # under a path
```

`--base` takes the whole address too, `https://example.com/library`: the one to give when the
export is not served where `website: url:` says, for the feeds and the pictures beside a link.

From Python it is `website.export.export_site(app, 'public', base='/library')`.

It draws every page of `pages/` as the visitor sees it and follows their links, so
the page of each record and the further pages of a list come by themselves. `about`
is `about/index.html`, the second page of a list `page/2/`, or `<id>/2/` for a list
with an `id`. Images are copied in the size they are shown, under a name that holds
a hash of their content. A page called `404` is what the host answers with when
there is no file.

Left out: the pages the visitor may not see, the login, the widgets with
`viewer: true`, what says `access: $user` or `$anonymous`. The report names the
pages left out and the links that lead nowhere.

Run it again after a change: only the files that differ are written, the ones no
longer needed are removed, and what you put beside them (a `CNAME`) stays. It wants
a new folder, or one it wrote. A page with a mistake stops it before it writes.

## Many sites in one application

For who keeps a number of small sites, written in one place and exported, with one
application that answers the forms of them all:

```yaml
# config.yaml
website:
  base: /sites
  sites: sites                                 # in place of `folder:`
  forms:
    url: https://app.example.com/sites         # where the sites are mounted, as the browser reaches it
```

Each folder of `sites/` that holds a `site.yaml` is a site, made as above, and answers at
`/sites/<its name>/`. Its public address is the `url:` of its own `site.yaml`,
`https://example.org`: the export is written for there, and its forms are accepted from
there, as the browser shows it. The `origins:` in `config.yaml` may write to any of them.

```bash
uv run kitebase run website-css                               # of all of them, or `--site bakery`
uv run kitebase run website-export public/bakery --site bakery
```

From Python it is `with website.routes.choose(app, 'bakery'):` around `export_site`. What
the sites share, a theme or a widget, belongs to a plugin of the application. The data and
the role `website.visitor` are one for all, and nobody logs in: a site with its own readers
or writers wants its own application.

## Tests

```bash
(cd commons/demo && uv run pytest ../plugins/website/tests)
```
