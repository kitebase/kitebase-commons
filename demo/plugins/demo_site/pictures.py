"""The photos of the demo's products: drawn, so that they belong to nobody.

One flat picture for each product code, and the wide one of the home page:

    (cd commons/demo && uv run python plugins/demo_site/pictures.py)    # writes site/assets/front.jpg
"""
import io
from pathlib import Path

from PIL import Image, ImageDraw

SIZE = (1200, 900)
TWICE = 2               # drawn at twice the size and reduced, for smooth edges
INK, PAPER, SHADE = '#1f2a37', '#fdfcf9', '#d9d4c9'


class Sheet:
    """A coloured ground to draw on, in the coordinates of the final picture."""

    def __init__(self, ground: str, size=SIZE) -> None:
        self.size = size
        self.image = Image.new('RGB', (size[0] * TWICE, size[1] * TWICE), ground)
        self.draw = ImageDraw.Draw(self.image)

    def box(self, x, y, w, h, fill, round_=0):
        self.draw.rounded_rectangle([v * TWICE for v in (x, y, x + w, y + h)], round_ * TWICE, fill=fill)

    def shape(self, points, fill):
        self.draw.polygon([(x * TWICE, y * TWICE) for x, y in points], fill=fill)

    def turned(self, other: 'Image.Image', angle: float, x: int, y: int) -> None:
        """Paste a transparent picture turned by `angle`, centred at x, y."""
        t = other.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)
        self.image.paste(t, (x * TWICE - t.width // 2, y * TWICE - t.height // 2), t)

    def jpeg(self) -> bytes:
        out = io.BytesIO()
        self.image.resize(self.size, Image.Resampling.LANCZOS).save(out, 'JPEG', quality=86)
        return out.getvalue()


def piece(w, h):
    image = Image.new('RGBA', (w * TWICE, h * TWICE), (0, 0, 0, 0))
    return image, ImageDraw.Draw(image)


def ream(s: Sheet, x, y, w, h, band: str) -> None:
    """A pack of paper, seen from the front and a little from above."""
    lean = 60
    s.shape([(x, y), (x + lean, y - 70), (x + w + lean, y - 70), (x + w, y)], '#ffffff')
    s.shape([(x + w, y), (x + w + lean, y - 70), (x + w + lean, y + h - 70), (x + w, y + h)], SHADE)
    s.box(x, y, w, h, PAPER)
    for n in range(1, h // 12):
        s.box(x, y + n * 12, w, 1, '#e8e4da')
    s.box(x + w * 0.3, y, w * 0.4, h, band)
    s.shape([(x + w * 0.3, y), (x + w * 0.3 + lean, y - 70), (x + w * 0.7 + lean, y - 70), (x + w * 0.7, y)], band)


def pen(colour: str):
    image, d = piece(640, 56)
    t = TWICE
    d.rounded_rectangle([60 * t, 8 * t, 620 * t, 48 * t], 20 * t, fill=colour)
    d.polygon([(64 * t, 10 * t), (64 * t, 46 * t), (12 * t, 30 * t), (12 * t, 26 * t)], fill='#c9ced6')
    d.rectangle([410 * t, 8 * t, 422 * t, 48 * t], fill='#c9ced6')
    d.rounded_rectangle([430 * t, 2 * t, 600 * t, 12 * t], 5 * t, fill='#c9ced6')
    return image


def marker(colour: str):
    image, d = piece(560, 110)
    t = TWICE
    d.polygon([(8 * t, 40 * t), (80 * t, 24 * t), (80 * t, 86 * t), (8 * t, 62 * t)], fill=colour)
    d.rounded_rectangle([76 * t, 10 * t, 300 * t, 100 * t], 14 * t, fill=INK)
    d.rounded_rectangle([280 * t, 4 * t, 552 * t, 106 * t], 20 * t, fill=colour)
    return image


def book(cover: str):
    image, d = piece(420, 560)
    t = TWICE
    d.rounded_rectangle([0, 0, 420 * t, 560 * t], 10 * t, fill=cover)
    d.rectangle([50 * t, 0, 62 * t, 560 * t], fill=(255, 255, 255, 60))
    d.rounded_rectangle([120 * t, 120 * t, 360 * t, 220 * t], 6 * t, fill=PAPER)
    for y in range(40, 540, 40):
        d.ellipse([14 * t, y * t, 32 * t, (y + 18) * t], fill=PAPER)
    return image


def paper_a4(s):
    ream(s, 330, 420, 480, 250, '#2f6f9f')


def paper_a3(s):
    ream(s, 210, 420, 720, 250, '#b4552d')


def card(s):
    for n, colour in enumerate(('#b8c7b0', '#e3c48d', '#d99a8b', '#f4efe4')):
        image, d = piece(420, 560)
        d.rounded_rectangle([0, 0, 420 * TWICE, 560 * TWICE], 6 * TWICE, fill=colour)
        s.turned(image, 18 - n * 12, 480 + n * 80, 460)


def pens(colour, other):
    def draw(s):
        s.turned(pen(colour), 32, 560, 380)
        s.turned(pen(colour), 32, 640, 520)
        s.turned(pen(other), 32, 720, 660)
    return draw


def highlighter(s):
    s.box(230, 610, 740, 60, '#f7e36b')
    s.turned(marker('#f2c811'), 24, 620, 420)


def binding(s):
    s.turned(book('#7a2e3a'), 8, 480, 460)
    s.turned(book('#2d4f5e'), -7, 740, 470)


# code: the ground, and what stands on it
PRODUCTS = {
    'CP-A4-80': ('#dfe8ee', paper_a4), 'CP-A3-80': ('#f0e2d6', paper_a3), 'CD-A4-200': ('#e7e3f0', card),
    'PN-BLUE': ('#e6ecf6', pens('#1d4f91', '#16386a')), 'PN-RED': ('#f6e4e1', pens('#b3261e', '#7f1a15')),
    'MK-YEL': ('#eef0e2', highlighter), 'SV-BIND': ('#e8ddd0', binding),
}


def photo(code: str) -> bytes:
    ground, draw = PRODUCTS[code]
    sheet = Sheet(ground)
    draw(sheet)
    return sheet.jpeg()


def front() -> bytes:
    """A desk from above, its left side empty for the title."""
    s = Sheet('#24364a', (1800, 900))
    s.box(0, 640, 1800, 260, '#1d2c3d')
    ream(s, 1060, 440, 460, 260, '#c65d32')
    s.turned(book('#7a2e3a'), 12, 1640, 420)
    s.turned(pen('#e3b341'), 14, 1050, 780)
    s.turned(marker('#8fb8a2'), -18, 1500, 770)
    return s.jpeg()


if __name__ == '__main__':
    target = Path(__file__).resolve().parents[2] / 'site/assets/front.jpg'
    target.write_bytes(front())
    print(target)
