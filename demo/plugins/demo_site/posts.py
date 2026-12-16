"""The first posts of the demo's blogs, the one of the shop and the one of the workshop:
days from today, text, tags, cover.

The cover is the photo of a product (pictures.py). One post waits for its day and one is
a draft, so that the list in the admin shows what each looks like.
"""
from typing import Any, Dict, List

BLOGS = {'blog': 'Blog', 'workshop': 'From the workshop'}

POSTS: List[Dict[str, Any]] = [
    {'title': 'How to read the weight of a paper', 'days': -30, 'author': 'Alex Carter',
     'cover': 'CP-A4-80', 'tags': ['Topics/Paper'],
     'summary': 'What 80 grams means, and when it is worth paying for more.',
     'body': """The number on the wrapper is what **one square metre** weighs. A sheet of A4 is a
sixteenth of that: at 80 grams, five grams of paper.

## Which one to choose

| Weight | Good for |
|---|---|
| 80 g/m2 | letters, drafts, everything printed on one side |
| 100 g/m2 | reports printed on both sides |
| 200 g/m2 | covers, invitations, dividers |

Weight is not thickness. A paper with more air in it is thicker and weighs the same, and it feels
better in the hand. Ask for a few sheets of each before you buy a box: [we send them](/contact).
"""},
    {'title': 'Why we still bind by hand', 'blog': 'workshop', 'days': -12, 'author': 'Alex Carter',
     'cover': 'SV-BIND', 'tags': ['Topics/Binding'],
     'summary': 'A machine does forty an hour. Here is what it cannot do.',
     'body': """Our machine glues the spine of forty reports an hour, and for a report it is the right
thing. A thesis is opened for thirty years.

## What the hand adds

- The sections are **sewn**, so no page ever comes loose.
- The book lies open on a table without being held.
- The cloth is chosen with the sheet beside it, not from a screen.

Leave it in the morning, take it the next day.
"""},
    {'title': 'Repairing a book from 1931', 'blog': 'workshop', 'days': -5, 'author': 'Sam Reed',
     'tags': ['Topics/Binding'],
     'summary': 'The spine was gone and the pages were fine. They usually are.',
     'body': """It came in a shoe box. The cloth had split along the spine, as it does where a hand pulls
the book off the shelf, and the sewing underneath had never moved.

1. Lift the old cloth, and keep it.
2. Line the spine with linen.
3. New cloth on the spine, the old one back over it.

Two days, most of them waiting for the glue.
"""},
    {'title': 'Which paper for a fountain pen', 'days': -9, 'author': 'Alex Carter',
     'tags': ['Topics/Paper', 'Topics/Pens'],
     'pictures': {'counter-pens.jpg': 'PN-RED'},
     'summary': 'The ink spreads, or it does not dry. The sheet decides which.',
     'body': """A fountain pen lays down more ink than a ballpoint, and the paper has to hold it.

- On a **rough** sheet the line spreads into the fibres.
- On a **glossy** one it stays on top, and the hand drags it away.
- A smooth paper of 90 grams or more is the place in between.

![Pens on the counter](counter-pens.jpg "The ones we try every paper with")

Bring your pen: we keep a sheet of each on the counter.
"""},
    {'title': 'The shop is closed on the last day of the year', 'days': -2,
     'summary': 'We count every sheet once a year, with the door closed.',
     'tags': ['Topics/The shop'],
     'body': """We count every sheet once a year, and we do it with the door closed. What is ordered by
noon of the day before leaves as always.
"""},
    {'title': 'Four pens for the new year', 'days': 20, 'author': 'Alex Carter', 'cover': 'PN-BLUE',
     'tags': ['Topics/Pens'], 'summary': 'This one waits for its day.',
     'body': 'We tried them for a month, on our own paper.\n'},
    {'title': 'Notes on recycled paper', 'days': None, 'tags': ['Topics/Paper'],
     'body': 'A draft: nobody sees it on the site until it has a day.\n'},
]
