# webslides

Presentations written as pages of the site. A talk is a page, a slide is a widget, and
what you already have works in it: the other widgets, the themes, the pictures, the
export. There is no other program to learn and no file to carry around: a talk is an
address, or a PDF.

It wants the plugin [`website`](../website/README.md). After adding it to `config.yaml`,
compile the styles once: `kitebase run website-css`.

## A talk

```yaml
# site/pages/slides/paper.yaml
title: How paper is made
frame: slides
theme: dusk                 # any theme; the one of the site without it
content:
  - type: slides
    text: |
      # How paper is made
      From the tree to the ream

      ---

      ## Three things are needed
      - fibres
      - water
      - patience

      Note: Pass the samples around here.

  - type: slide
    title: The mill
    columns: 3
    items:
      - {span: 2, content: [{type: image, src: /_assets/mill.jpg, alt: The mill}]}
      - content: [{type: richtext, text: "- since 1890\n- on the river"}]
    notes: It is open to visitors in May.
```

- **`slides`** holds several slides in Markdown, divided by a line `---`. A slide that opens
  with a `#` title is a cover, in the middle of the screen.
- **`slide`** is one, for when words are not enough: a title, a text, and a grid whose cells
  (`span`, `rows`, `content`) fill the height that is left. An image alone in a cell is shown
  whole; with a `ratio` it fills the cell, cropped. With `full: true` the grid goes to the
  edges of the screen, for a picture or a video with nothing around it.
- Both take a `tone`; `slide` also an `image` behind it.

A slide has a size, 60 by 33.75 rem (45 in the `classic` format), and the screen scales it: it looks the same on a laptop
and on a projector. So a text that is too long does not shrink. Divide it in two: the console
of the browser says which slide holds more than it shows.

## Header and footer

What every slide carries is said once, by a `deck` at the top of the page, and lies in the
margins. Kept in a particle it is the same for all your talks, and each may change a word:

```yaml
# site/particles/deck.yaml
type: deck
title: true                 # the title of each slide goes up in the header
logo: /_assets/mill.svg
footer: Ada's papers
```

```yaml
content:
  - {include: deck, with: {header: How paper is made}}
```

With `title: true` the title leaves the slide for the header, on one line, and the content has
its room; in Markdown it is the `##` the slide opens with. `number: false` takes the number
away. Covers and slides with `full` carry nothing.

`format: classic` is for a projector of 4:3: the slides are as wide as before and taller, so
what was written for the usual `wide`, 16:9, still fits. The other way round it may not: write
in `wide`, and change when you find the old projector.

## Chapters, versions, slides put aside

A chapter is a [particle](../website/README.md#a-page), a list of slides in a file of its own:

```yaml
content:
  - include: paper/history
  - include: paper/mill
```

Two talks may include the same chapters, a short one and a long one. A slide with
`disabled: true` is not in the page at all.

## Further looks

`detail: true` on a `slide`, or a line `Detail:` alone at the top of one in Markdown, makes it
a further look at the slide before it. Who goes on skips it, who goes down opens it: what you
show if somebody asks.

| key | |
|---|---|
| right, space, page down | the next slide, past the details |
| left, page up | back; from a detail, to its slide |
| down, up | into the details, and out |
| home, end | the first, the last |
| F | full screen |

On a touch screen, swipe. The bar at the bottom goes when the mouse rests. The address says where you are, `#4` or `#4.1`, and a link may lead
to a slide by its number or by its `id:`.

## The speaker's panel

```yaml
# config.yaml, on the computer you speak from
webslides:
  panel: true
```

`/slides-panel` shows the slide, the next one, the notes, the time and the list of the slides.
**Show on the screen** opens the presentation in a window of its own: drag it to the projector
and press F there. The two go together, whichever you move. The screen has to extend yours,
not copy it, or everybody sees the panel.

- **The ticks in the list** leave slides out for this time. They are kept in this browser; the
  file does not change, and who has the address of the presentation still finds them.
- **Going on passes through the details**, above the list, is for a remote control, which has
  no key to go down: 4, 4.1, 4.2, 5. The details without a tick are left out. Off, they wait
  for the down arrow.
- **The menu at the top** takes the screen to another presentation, and back to where you were.
- **The time** starts with the screen; a click starts it again.

`notes:`, or what follows a line `Note:` in Markdown, are for the panel and **not in the page**,
which anybody may read. But a site does not know its staff, so where the panel is on, whoever
reaches the site can read the notes: turn it on where you speak, not on the public server. It
is never in an export.

## On paper

```bash
kitebase run webslides-pdf slides/paper              # paper.pdf, a slide to a page
kitebase run webslides-pdf slides/paper talk.pdf --no-details
```

It prints with Chrome, Chromium or Edge, the first it finds or the one `KITEBASE_CHROME`
names, and needs no server running. Only what a visitor may see is printed.

## When it is not for you

There are no animations, no editor on the screen and no PowerPoint file: if somebody else has
to change the slides in an office program, write them there.

## Tests

```bash
cd demo && uv run pytest -q ../plugins/webslides/tests
```
