"""Make every picture that shows the Oudex penguin again, from brand/logo.png.

usage: python tools/make_brand.py

Oudex.ico                    the program, its shortcuts and the installer
docs/logo.png, banner.png    README.md
brand/social-preview.png     to choose by hand in the settings of the GitHub repository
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
DARK, NIGHT, AMBER, PALE = (0x25, 0x4A, 0x36), (0x0D, 0x15, 0x11), '#E8B05C', '#DFE9DF'
ARABIC = '\ufe94\ufef4\ufe91\ufeae\ufecc\ufedf\ufe8d'   # joined letters from left to right: Pillow does not shape Arabic
LABELS = (('Français', '#2A7D4C', 'white'), ('English', '#7FCF95', '#121C17'), ('Español', AMBER, '#121C17'),
          (ARABIC, PALE, '#121C17'), ('Windows', '#3A5A47', 'white'))


def penguin(size: int) -> Image.Image:
    logo = Image.open(BRAND / 'logo.png').convert('RGBa')   # premultiplied: no pale line on a dark background
    picture = logo.resize((size, size), Image.LANCZOS).convert('RGBA')
    if size > 32:
        return picture
    sharp = picture.convert('RGB').filter(ImageFilter.UnsharpMask(0.6, 90, 0)).convert('RGBA')
    sharp.putalpha(picture.getchannel('A'))
    return sharp


def gradient(width: int, height: int) -> Image.Image:
    small = Image.new('RGB', (64, 64))
    small.putdata([tuple(round(a + (b - a) * (0.6 * x + 0.4 * y) / 63) for a, b in zip(DARK, NIGHT)) for y in range(64) for x in range(64)])
    return small.resize((width, height), Image.BICUBIC)


def font(size: float, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / ('segoeuib.ttf' if bold else 'segoeui.ttf')), round(size))


def icon() -> None:
    pictures = [penguin(size) for size in ICON_SIZES]
    pictures[-1].save(ROOT / 'Oudex.ico', sizes=[picture.size for picture in pictures], append_images=pictures[:-1])


def wizard() -> None:
    for scale, name in ((1, ''), (2, '-200')):
        width, height = 164 * scale, 314 * scale
        side, bird = gradient(width, height), penguin(136 * scale)
        side.paste(bird, ((width - bird.width) // 2, 70 * scale), bird)
        draw = ImageDraw.Draw(side)
        draw.text((width / 2, 226 * scale), 'Oudex', font=font(26 * scale, True), fill=PALE, anchor='mm')
        draw.rectangle((width / 2 - 16 * scale, 248 * scale, width / 2 + 16 * scale, 250 * scale), fill=AMBER)
        side.save(BRAND / f'wizard{name}.bmp')
        corner, bird = Image.new('RGB', (55 * scale, 55 * scale), 'white'), penguin(53 * scale)
        corner.paste(bird, (scale, scale), bird)
        corner.save(BRAND / f'wizard-small{name}.bmp')


def board(width: int, height: int, bird_size: int, zoom: float, target: Path) -> None:
    k = 2   # drawn twice as large, for smooth edges
    picture, bird = gradient(width * k, height * k), penguin(bird_size * k)
    picture.paste(bird, (40 * k, (height - 6 - bird_size) // 2 * k), bird)
    draw = ImageDraw.Draw(picture)
    draw.rectangle((0, (height - 6) * k, width * k, height * k), fill=AMBER)
    left, middle = (60 + bird_size) * k, (height - 6) / 2 * k

    def text(down: float, words: str, size: float, colour: str, bold: bool = False) -> None:
        draw.text((left - (4 * k if bold else 0), middle + down * zoom * k), words, font=font(size * k, bold), fill=colour, anchor='lm')
    text(-78, 'Oudex', 92 * zoom, 'white', bold=True)
    text(-4, 'Export & trading management', 34 * zoom, AMBER)
    text(44, 'Shipments · Customs · Liquidations · Invoices · Payments', 24, '#C9D8CD')
    x, y, letters = left, middle + 100 * zoom * k, font(20 * k, True)
    for label, back, front in LABELS:
        length = draw.textlength(label, font=letters) + 36 * k
        draw.rounded_rectangle((x, y - 19 * k, x + length, y + 19 * k), 19 * k, fill=back)
        draw.text((x + length / 2, y), label, font=letters, fill=front, anchor='mm')
        x += length + 12 * k
    picture.resize((width, height), Image.LANCZOS).save(target, optimize=True)


def main() -> None:
    icon()
    penguin(512).save(ROOT / 'docs' / 'logo.png', optimize=True)
    wizard()
    board(1280, 360, 283, 1, ROOT / 'docs' / 'banner.png')
    board(1280, 640, 440, 1.12, BRAND / 'social-preview.png')


if __name__ == '__main__':
    main()
