"""Make every picture that shows the Oudex panda again, from brand/logo.png.

usage: python tools/make_brand.py

Oudex.ico                    the program, its shortcuts and the installer
docs/logo.png, banner.png    README.md
brand/social-preview.png     to choose by hand in the settings of the GitHub repository
app/qt_ui/assets/mark.png    beside the name of the program, in the interface
brand/wizard*.bmp            the windows of the installer
"""
from __future__ import annotations

import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
BRAND = ROOT / 'brand'
FONTS = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Fonts'
ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
CREAM, SAND = (0xFE, 0xFB, 0xF6), (0xED, 0xE1, 0xCE)
FOREST, LEAF, INK, GREY = '#0B3B20', '#1F7A41', '#14231A', '#56655A'
ARABIC = '\ufe94\ufef4\ufe91\ufeae\ufecc\ufedf\ufe8d'   # joined letters from left to right: Pillow does not shape Arabic
LABELS = (('Français', FOREST, 'white'), ('English', LEAF, 'white'), ('Español', '#8BD09A', INK),
          (ARABIC, '#D9C9AE', INK), ('Windows', INK, 'white'))


def panda(size: int) -> Image.Image:
    logo = Image.open(BRAND / 'logo.png').convert('RGBa')   # premultiplied: no line around the bear
    picture = logo.resize((size, size), Image.LANCZOS).convert('RGBA')
    if size > 32:
        return picture
    sharp = picture.convert('RGB').filter(ImageFilter.UnsharpMask(0.6, 90, 0)).convert('RGBA')
    sharp.putalpha(picture.getchannel('A'))
    return sharp


def gradient(width: int, height: int) -> Image.Image:
    small = Image.new('RGB', (64, 64))
    small.putdata([tuple(round(a + (b - a) * (0.6 * x + 0.4 * y) / 63) for a, b in zip(CREAM, SAND)) for y in range(64) for x in range(64)])
    return small.resize((width, height), Image.BICUBIC)


def font(size: float, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / ('segoeuib.ttf' if bold else 'segoeui.ttf')), round(size))


def mark(height: int = 232) -> Image.Image:
    """The bear alone with a thin cream edge, for the dark side of the interface."""
    logo = Image.open(BRAND / 'logo.png').convert('RGBA')
    logo = logo.crop(logo.getchannel('A').getbbox())
    edge = 22   # on the picture of 1024
    picture = Image.new('RGBA', (logo.width + 2 * edge, logo.height + 2 * edge))
    picture.paste(logo, (edge, edge))
    outline = picture.getchannel('A').point(lambda alpha: 255 if alpha > 127 else 0)
    for _ in range(edge // 2 - 2):
        outline = outline.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.ModeFilter(5))
    back = Image.new('RGBA', picture.size, '#F5ECDF')
    back.putalpha(outline.filter(ImageFilter.GaussianBlur(2)))
    back.alpha_composite(picture)
    return back.convert('RGBa').resize((round(back.width * height / back.height), height), Image.LANCZOS).convert('RGBA')


def icon() -> None:
    pictures = [panda(size) for size in ICON_SIZES]
    pictures[-1].save(ROOT / 'Oudex.ico', sizes=[picture.size for picture in pictures], append_images=pictures[:-1])


def wizard() -> None:
    for scale, name in ((1, ''), (2, '-200')):
        width, height = 164 * scale, 314 * scale
        side, bear = gradient(width, height), panda(136 * scale)
        side.paste(bear, ((width - bear.width) // 2, 70 * scale), bear)
        draw = ImageDraw.Draw(side)
        draw.text((width / 2, 226 * scale), 'Oudex', font=font(26 * scale, True), fill=FOREST, anchor='mm')
        draw.rectangle((width / 2 - 16 * scale, 248 * scale, width / 2 + 16 * scale, 250 * scale), fill=LEAF)
        side.save(BRAND / f'wizard{name}.bmp')
        corner, bear = Image.new('RGB', (55 * scale, 55 * scale), 'white'), panda(53 * scale)
        corner.paste(bear, (scale, scale), bear)
        corner.save(BRAND / f'wizard-small{name}.bmp')


def board(width: int, height: int, bear_size: int, zoom: float, target: Path) -> None:
    k = 2   # drawn twice as large, for smooth edges
    picture, bear = gradient(width * k, height * k), panda(bear_size * k)
    picture.paste(bear, (40 * k, (height - 6 - bear_size) // 2 * k), bear)
    draw = ImageDraw.Draw(picture)
    draw.rectangle((0, (height - 6) * k, width * k, height * k), fill=FOREST)
    left, middle = (60 + bear_size) * k, (height - 6) / 2 * k

    def text(down: float, words: str, size: float, colour: str, bold: bool = False) -> None:
        draw.text((left - (4 * k if bold else 0), middle + down * zoom * k), words, font=font(size * k, bold), fill=colour, anchor='lm')
    text(-78, 'Oudex', 92 * zoom, FOREST, bold=True)
    text(-4, 'Export & trading management', 34 * zoom, LEAF)
    text(44, 'Shipments · Customs · Liquidations · Invoices · Payments', 24, GREY)
    x, y, letters = left, middle + 100 * zoom * k, font(20 * k, True)
    for label, back, front in LABELS:
        length = draw.textlength(label, font=letters) + 36 * k
        draw.rounded_rectangle((x, y - 19 * k, x + length, y + 19 * k), 19 * k, fill=back)
        draw.text((x + length / 2, y), label, font=letters, fill=front, anchor='mm')
        x += length + 12 * k
    picture.resize((width, height), Image.LANCZOS).save(target, optimize=True)


def main() -> None:
    icon()
    panda(512).save(ROOT / 'docs' / 'logo.png', optimize=True)
    mark().save(ROOT / 'app' / 'qt_ui' / 'assets' / 'mark.png', optimize=True)
    wizard()
    board(1280, 360, 283, 1, ROOT / 'docs' / 'banner.png')
    board(1280, 640, 440, 1.12, BRAND / 'social-preview.png')


if __name__ == '__main__':
    main()
