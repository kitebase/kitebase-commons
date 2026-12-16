# blog

One blog or more over the documents. A blog is a container of the plugin `dms`, and a post
is a note of it: its text is a markdown file on disk, and the day it comes out, its address
and its cover are in the envelope of the file. There is no table of posts.

**[What it is for, and how one works with it](help/en/about.md)** is the text the users find
in the guide of the application. This page is for who installs it and builds the site.

Its pages are drawn by the plugin [website](../website/README.md), and chapter 8 of
[its tutorial](../website/TUTORIAL.md) builds a blog from nothing. How the notes and the
pictures are kept is in [dms](../dms/README.md).

## Setting it up

```yaml
# config.yaml
plugins:
  - path: ../commons/plugins
    include: [acl, website, blog]
```

and the root of the documents, as the README of `dms` says. Then the entry in the menu,
and the permission for whoever reads the site:

```yaml
# menu.yaml of the application
menu_items:
  blog: { label: Blog, icon: newspaper, action: stack_push, panel: blog_list }

# acl.yaml of the application
roles:
  website.visitor:
    grants: [blog.read]
```

`dms` gets three columns for it: `kitebase db-sync`.

## Which container is a blog

The first post makes a container `blog`. For another, make the container and choose
**Make it a blog** in the list of the containers; it wants `dms.share`, as Who sees it
does. The choice is written on disk, in the manifest of the container:

```yaml
# media/dms/sport/.container.yaml
label: Sport
restricted: false
blog: true
```

A note of any other container is never a post, whatever it says. **No longer a blog** takes
the posts off the site and leaves them as they are.

Two blogs are worth it when other people write them, or when a reader would call them two.
For the subjects of one, the tags are enough.

## Writing

**New post** asks for a title and opens the text. **Publish** asks for the rest:

| | |
|---|---|
| Published | the day it comes out; empty it is a draft, and a day to come is waited for |
| Address | proposed from the title, and of one post only in its blog. A change of title leaves it alone |
| Author, Summary | free |
| Cover | one of the pictures of the container, brought in with **Add pictures** |

The text takes pictures too, from the button Picture of the note: they are those of the
container, and each may have a caption, which the site shows under it. The cover is not
among them unless you put it there.

To take a post back, publish it without a day: it keeps its address. The tags are those
of the card of the document.

On disk it is a file that can be written with any editor, and read again with Rebuild the
index. `published` is all it needs; without `slug` the address comes from the title:

```markdown
---
uuid: 7b0c1a52-0f0e-4b57-9b1e-1f0f4c3d2a11
kind: note
title: How to read the weight of a paper
tags: [Topics/Paper]
fields: {published: 2026-12-16, summary: What 80 grams means.}
---
The number on the wrapper...
```

## On the site

Three endpoints, which give what is out and nothing else:

| endpoint | params | |
|---|---|---|
| `blog_posts` | `blog`, `tag`, `related`, `posts`, `last`, `variants` | the posts, the last first |
| `blog_post` | `blog`, `slug`, `variants` | one, with its text in `body` |
| `blog_tags` | `blog`, `post`, `slug` | the tags of what is out, or those of one post |

`blog` is the code of the container. Without it `blog_posts` gives the posts of all the
blogs, and `blog_post` wants it as soon as there are two.

A post says `blog` and `blog_label`, `slug`, `title`, `published`, `author`, `summary`, `tags`, `cover` (none when it
has none). `variants: {cover: medium}` gives the cover the size of a media variant, and for
`blog_post` `body` is the size of the pictures in the text: `{cover: large, body: large}`.

```yaml
# site/pages/blog/index.yaml
title: Blog
content:
  - type: section
    width: wide
    content:
      - type: list
        endpoint: blog_posts
        params: {blog: blog, variants: {cover: medium}}
        item: {type: card, image: "{cover}", title: "{title}", text: "{published|date}", href: "/blog/{slug}"}
        columns: 3
        page_size: 9
```

```yaml
# site/pages/blog/[slug].yaml
title: "{record.title}"
record:
  endpoint: blog_post
  params: {blog: blog, slug: "{path.slug}", variants: {cover: large, body: large}}
image: "{record.cover}"          # beside a link to it, on a social network
content:
  - type: section
    content:
      - {type: richtext, text: "# {record.title}\n{record.published|date}"}
      - {type: image, src: "{record.cover}", ratio: wide}
      - {type: richtext, text: "{record.body}"}
```

### Categories

They are the tags, the ones of the posts that are out. `blog_tags` says of each its `slug`,
`topics-paper` for Topics/Paper, the `tag`, its last piece as `label`, and how many
`posts` it has. A row of small buttons leads to their pages:

```yaml
- type: list
  endpoint: blog_tags
  params: {blog: blog}
  item: {type: button, label: "{label} ({posts})", href: "/blog/tag/{slug}", style: outline, size: small}
  flow: inline
  empty: ""
```

```yaml
# site/pages/blog/tag/[tag].yaml
title: "{record.label}"
record:
  endpoint: blog_tags
  params: {blog: blog, slug: "{path.tag}"}
content:
  - type: section
    content:
      - {type: richtext, text: "# {record.label}"}
      - type: list
        endpoint: blog_posts
        params: {blog: blog, tag: "{record.tag}"}
        item: {type: line, note: "{published|date}", title: "{title}", href: "/blog/{slug}"}
        page_size: 30
```

A category no post has is a page that does not exist. One that gathers others, Topics, has
a page when a post has that tag itself.

### See also

`related` gives the posts that share a tag with one, the closest first. At the end of the
page of a post:

```yaml
- type: list
  title: See also
  endpoint: blog_posts
  params: {blog: blog, related: "{record.slug}", last: 4}
  item: {type: line, note: "{published|date}", title: "{title}", href: "/blog/{slug}"}
  empty: ""                        # with none, the title is not there either
```

### The feed

On the page of the list, for who follows the blog with a reader of feeds: it is
`/blog/feed.xml`, and it wants `website: url:`.

```yaml
feed:
  from: {endpoint: blog_posts, params: {blog: blog}}
  item: {title: "{title}", href: "/blog/{slug}", text: "{summary}", date: "{published}"}
```

### Other lists

Other lists are the same with other parameters: the last five of a tag,
`{tag: Topics/Paper, last: 5}`; a few chosen by hand, in the order they are written,
`{posts: [why-we-still-bind-by-hand, sport/the-final]}`, with its blog where two could have the
same address. One that is not out is left out. A list of more than one blog links each post to
its own with `href: "/{blog}/{slug}"`.

A site exported as files holds what was out that day: a post with a day to come appears
with the first export after it.

## Who sees what

The reader holds `blog.read` and nothing on the documents, so no page can show a draft by
mistake. It is one permission for all the blogs: the pages of a reserved one say `access:`,
and a list of all of them does not belong on a public page. Who writes the posts is whoever writes the documents of the container: to reserve
it to a few, give it its readers (Who sees it, in the containers).

## Tests

    (cd commons/demo && uv run pytest -q ../plugins/blog/tests)
