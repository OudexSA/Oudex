"""Make the user guides: docs/Oudex_User_Guide_<EN|FR|AR>.pdf.

usage: python tools/make_user_guides.py [en] [fr] [ar] [--pictures FOLDER]

The texts are in docs/guide/<language>.md, with the same chapters, figures and tables in each language.
The pictures are taken from the program with invented data (tools/guide_pictures.py); --pictures keeps
them in a folder and uses those already there.

Marks of the texts, besides **bold**, `code`, lists and tables:
    [[btn_new]]          the label of the program with this translation key
    {ref:shipments}      a link to a chapter, with its page
    # {#shipments} Title a chapter; ## and ### are its sections
    > note: text         also important, caution and tip
    ![dashboard] Title   a picture; the lines (1), (2)... below explain its marks
    !![a] Title || [b] Title    two pictures side by side
    = result = a - b     a formula
    @flow a | b | c      a chain of steps
"""
from __future__ import annotations

import argparse
import base64
import html
import io
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault('QTWEBENGINE_DISABLE_SANDBOX', '1')
os.environ.setdefault('QTWEBENGINE_CHROMIUM_FLAGS', '--disable-gpu')

from app.branding import USER_GUIDES  # noqa: E402
from app.qt_ui.i18n import TRANSLATIONS  # noqa: E402
from app.version import APP_VERSION  # noqa: E402

TEXTS = ROOT / 'docs' / 'guide'
STYLE = TEXTS / 'guide.css'
TEXT_WIDTH_MM = 174
FULL_WIDTH_MM, FULL_WIDTH_PX, MAX_HEIGHT_MM = 171, 1024, 132   # of a picture
MARGINS_MM = 18, 25, 18, 20   # left, top, right, bottom
NOTICES = ('note', 'important', 'caution', 'tip')


class Guide:
    """One text, read into HTML."""

    def __init__(self, language: str, pictures: dict | None = None, folder: Path | None = None) -> None:
        self.language, self.pictures, self.folder = language, pictures, folder
        self.words: dict[str, str] = {}
        self.chapters: list[dict] = []        # id, title, sections [(id, title)]
        self.figures: list[tuple[str, int]] = []   # name, number of explained marks
        self.keys: set[str] = set()
        self.shape: list[str] = []            # the kinds of blocks, to compare the languages
        self.pages: dict[str, int] = {}
        head, self.body = (TEXTS / f'{language}.md').read_text(encoding='utf-8').split('\n---\n', 1)
        for line in head.splitlines():
            if ':' in line:
                key, value = line.split(':', 1)
                self.words[key.strip()] = value.strip()
        self.words['version'] = APP_VERSION

    # -- inside a line ------------------------------------------------------
    def label(self, key: str) -> str:
        self.keys.add(key)
        text = TRANSLATIONS[self.language][key]
        return re.sub(r'\s*\(EUR\)$', '', text)

    def inline(self, text: str) -> str:
        text = re.sub(r'\{version\}', APP_VERSION, text)
        text = html.escape(text, quote=False)
        text = re.sub(r'(?<=\d) (?=\d|%)', '\u00a0', text)   # 4 000.00 stays on one line
        text = re.sub(r'`([^`]+)`', r'<code dir="ltr">\1</code>', text)
        text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)
        text = re.sub(r'\[\[(\w+)\]\]', lambda m: f'<b class="ui">{html.escape(self.label(m[1]), quote=False)}</b>', text)
        return re.sub(r'\{ref:([\w-]+)\}', self._reference, text)

    def _reference(self, found: re.Match) -> str:
        chapter = next(item for item in self.outline if item['id'] == found[1])
        page = self.pages.get(chapter['id'], 0)
        text = self.words['see'].format(number=chapter['number'], title=chapter['title'], page=page)
        return f'<a href="#{chapter["id"]}">{self.inline(text)}</a>'

    def _cell(self, text: str) -> str:
        """A reference that starts a cell starts with a capital."""
        return re.sub(r'^(<a [^>]*>)(\w)', lambda found: found[1] + found[2].upper(), self.inline(text))

    def plain(self, text: str) -> str:
        return html.unescape(re.sub(r'<[^>]+>', '', self.inline(text)))

    # -- blocks -------------------------------------------------------------
    def html(self) -> str:
        """Everything after the cover."""
        self.outline = self._outline()
        self.chapters, self.figures, self.shape, self._figure = self.outline, [], [], 0
        blocks = re.split(r'\n\s*\n', self.body.strip())
        out: list[str] = []
        self._section = 0
        for block in blocks:
            out.append(self._block(block))
        content = ''.join(out) + '</section>'
        return self._document(self._contents() + content)

    def cover(self) -> str:
        return self._document(self._cover())

    def _document(self, body: str) -> str:
        direction = 'rtl' if self.language == 'ar' else 'ltr'
        return (
            f'<!doctype html><html lang="{self.language}" dir="{direction}"><head><meta charset="utf-8">'
            f'<title>{html.escape(self.words["document_title"])}</title>'
            f'<style>{STYLE.read_text(encoding="utf-8")}</style></head><body>{body}</body></html>')

    def _outline(self) -> list[dict]:
        found: list[dict] = []
        for line in self.body.splitlines():
            if match := re.match(r'# \{#([\w-]+)\} (.+)', line):
                found.append({'id': match[1], 'title': match[2], 'number': len(found) + 1, 'sections': []})
            elif match := re.match(r'## (.+)', line):
                chapter = found[-1]
                chapter['sections'].append((f'{chapter["id"]}-{len(chapter["sections"]) + 1}', match[1]))
        return found

    def _block(self, block: str) -> str:
        lines = block.splitlines()
        first = lines[0]
        if match := re.match(r'# \{#([\w-]+)\} (.+)', first):
            chapter = next(item for item in self.outline if item['id'] == match[1])
            self._current, self._section = chapter, 0
            self.shape.append(f'chapter {match[1]}')
            opening = '' if chapter['number'] == 1 else '</section>'
            return (f'{opening}<section class="chapter"><header id="{chapter["id"]}">'
                    f'<span class="number">{self.words["chapter"]} {chapter["number"]}</span><h1>{self.inline(chapter["title"])}</h1></header>')
        if first.startswith('## '):
            identifier, title = self._current['sections'][self._section]
            self._section += 1
            self.shape.append('section')
            return f'<h2 id="{identifier}"><span>{self._current["number"]}.{self._section}</span>{self.inline(title)}</h2>'
        if first.startswith('### '):
            self.shape.append('task')
            return f'<h3>{self.inline(first[4:])}</h3>'
        if match := re.match(r'> (\w+): ', first):
            kind = match[1]
            assert kind in NOTICES, first
            self.shape.append(kind)
            text = ' '.join(line.removeprefix('>').strip() for line in lines)[len(kind) + 1:]
            return f'<aside class="{kind}"><strong>{self.words[kind]}</strong><p>{self.inline(text.strip())}</p></aside>'
        if first.startswith('!!['):
            parts = [re.match(r'!*\[(\w+)\] (.+)', part.strip()) for part in first.split('||')]
            self.shape.append('pair')
            return '<div class="pair">' + ''.join(self._picture(part[1], part[2], [], paper=True) for part in parts) + '</div>'
        if match := re.match(r'!\[(\w+)\] (.+)', first):
            marks = [re.match(r'\((\d+)\) (.+)', line) for line in lines[1:]]
            assert [int(mark[1]) for mark in marks] == list(range(1, len(marks) + 1)), first
            self.shape.append(f'figure {match[1]}')
            return self._picture(match[1], match[2], [mark[2] for mark in marks])
        if first.startswith('|'):
            rows = [[cell.strip() for cell in line.strip().strip('|').split('|')] for line in lines]
            assert len({len(row) for row in rows}) == 1, block
            self.shape.append(f'table {len(rows)}x{len(rows[0])}')
            head = ''.join(f'<th>{self.inline(cell)}</th>' for cell in rows[0])
            body = ''.join('<tr>' + ''.join(f'<td>{self._cell(cell)}</td>' for cell in row) + '</tr>' for row in rows[1:])
            return f'<table class="c{len(rows[0])}{" short" if len(rows) < 12 else ""}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'
        if first.startswith('= '):
            self.shape.append(f'formula {len(lines)}')
            return '<div class="formula">' + ''.join(f'<p>{self.inline(line[2:])}</p>' for line in lines) + '</div>'
        if first.startswith('@flow '):
            steps = [part.strip() for part in first[6:].split('|')]
            self.shape.append(f'flow {len(steps)}')
            return '<ol class="flow">' + ''.join(f'<li>{self.inline(step)}</li>' for step in steps) + '</ol>'
        for pattern, tag in ((r'\d+\. ', 'ol'), (r'- ', 'ul')):
            if re.match(pattern, first):
                items: list[str] = []
                for line in lines:
                    if re.match(pattern, line):
                        items.append(re.sub('^' + pattern, '', line))
                    else:
                        items[-1] += ' ' + line.strip()
                self.shape.append(f'{tag} {len(items)}')
                return f'<{tag}>' + ''.join(f'<li>{self.inline(item)}</li>' for item in items) + f'</{tag}>'
        self.shape.append('p')
        return f'<p>{self.inline(" ".join(lines))}</p>'

    def _picture(self, name: str, title: str, legend: list[str], paper: bool = False) -> str:
        self.figures.append((name, len(legend)))
        self._figure += 1
        image = marks = ''
        width = FULL_WIDTH_MM
        if self.pictures is not None:
            picture = self.pictures[name]
            assert len(picture['marks']) == len(legend), f'{name}: {len(picture["marks"])} marks, {len(legend)} explained'
            width = min(FULL_WIDTH_MM, FULL_WIDTH_MM * picture['width'] / FULL_WIDTH_PX, MAX_HEIGHT_MM * picture['width'] / picture['height'])
            image = f'<img src="{self._image(name)}">'
            marks = ''.join(self._mark(number, *place) for number, place in enumerate(picture['marks'], 1))
        size = '' if paper else f' style="width:{width:.1f}mm"'
        text = ''.join(f'<li><i>{number}</i><span>{self.inline(line)}</span></li>' for number, line in enumerate(legend, 1))
        return (
            f'<figure class="{"paper" if paper else "screen"}"><div class="picture" dir="ltr"{size}>{image}{marks}</div>'
            f'<figcaption><strong>{self.words["figure"]} {self._figure}</strong> {self.inline(title)}</figcaption>'
            + (f'<ol class="legend">{text}</ol>' if text else '') + '</figure>')

    @staticmethod
    def _mark(number: int, x: float, y: float, width: float, height: float, side: str) -> str:
        return (f'<div class="area" style="left:{x}%;top:{y}%;width:{width}%;height:{height}%"></div>'
                f'<i class="{side}" style="left:{x + (width if side.startswith("right") else 0)}%;top:{y}%">{number}</i>')

    def _image(self, name: str) -> str:
        from PIL import Image

        data = io.BytesIO()
        picture = Image.open(self.folder / f'{name}.png').convert('RGB')
        picture.thumbnail((1500, 1500), Image.Resampling.LANCZOS)
        picture.save(data, 'JPEG', quality=80, subsampling=0, optimize=True)
        return 'data:image/jpeg;base64,' + base64.b64encode(data.getvalue()).decode()

    # -- front matter -------------------------------------------------------
    def _cover(self) -> str:
        words = self.words
        icon = base64.b64encode(self._icon()).decode()
        facts = ''.join(f'<tr><th>{self.inline(words[f"cover_{key}"])}</th><td>{self.inline(words[f"cover_{key}_value"])}</td></tr>'
                        for key in ('product', 'edition', 'reader', 'system', 'licence'))
        return (f'<section class="cover"><div class="brand"><img src="data:image/png;base64,{icon}"><b>Oudex</b></div>'
                f'<div class="title"><p>{self.inline(words["cover_kind"])}</p><h1>{self.inline(words["cover_title"])}</h1>'
                f'<h2>{self.inline(words["cover_subtitle"])}</h2></div><table>{facts}</table></section>')

    @staticmethod
    def _icon() -> bytes:
        from PIL import Image

        icon = Image.open(ROOT / 'Oudex.ico')
        icon.size = max(icon.info['sizes'])
        data = io.BytesIO()
        icon.save(data, 'PNG')
        return data.getvalue()

    def _contents(self) -> str:
        lines = []
        for chapter in self.outline:
            for level, number, identifier, title in (
                ('one', str(chapter['number']), chapter['id'], chapter['title']),
                *(('two', f'{chapter["number"]}.{n}', identifier, title) for n, (identifier, title) in enumerate(chapter['sections'], 1)),
            ):
                lines.append(f'<a class="{level}" href="#{identifier}"><span>{number}</span><span>{self.inline(title)}</span>'
                             f'<em></em><b>{self.pages.get(identifier, 0) or ""}</b></a>')
        return f'<section class="contents"><h1>{self.words["contents"]}</h1><nav>{"".join(lines)}</nav></section>'


# ----------------------------------------------------------------------
# PDF
# ----------------------------------------------------------------------
class Printer:
    def __init__(self) -> None:
        from PySide6.QtWebEngineCore import QWebEnginePage
        from PySide6.QtWidgets import QApplication

        self.app = QApplication.instance() or QApplication(['guides'])
        self.page = QWebEnginePage()

    def _wait(self, signal, start) -> tuple:
        from PySide6.QtCore import QEventLoop, QTimer

        loop, result = QEventLoop(), []

        def done(*values) -> None:
            result.append(values)
            loop.quit()
        signal.connect(done)
        QTimer.singleShot(90_000, loop.quit)
        start()
        loop.exec()
        signal.disconnect(done)
        if not result:
            raise SystemExit('Chromium did not answer.')
        return result[0]

    def write(self, content: str, target: Path, margins: tuple = (0, 0, 0, 0)) -> None:
        from PySide6.QtCore import QMarginsF, QUrl
        from PySide6.QtGui import QPageLayout, QPageSize

        source = target.with_suffix('.html')
        source.write_text(content, encoding='utf-8')

        loaded, = self._wait(self.page.loadFinished, lambda: self.page.load(QUrl.fromLocalFile(str(source))))
        layout = QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait, QMarginsF(*margins), QPageLayout.Millimeter)
        _path, written = self._wait(self.page.pdfPrintingFinished, lambda: self.page.printToPdf(str(target), layout))
        if not (loaded and written):
            raise SystemExit(f'{target} could not be written.')


def places(path: Path) -> dict[str, int]:
    """The page of each chapter and section, once the cover is in front."""
    from pypdf import PdfReader

    document = PdfReader(path)
    return {name.lstrip('/'): document.get_destination_page_number(place) + 2 for name, place in document.named_destinations.items()}


def write_running_heads(guide: Guide, count: int, target: Path) -> None:
    """The lines above and below the text, for the pages after the cover. Qt prints no margin boxes."""
    from PySide6.QtCore import QMarginsF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPageLayout, QPageSize, QPainter, QPdfWriter

    arabic = guide.language == 'ar'
    writer = QPdfWriter(str(target))
    writer.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait, QMarginsF(0, 0, 0, 0)))
    writer.setResolution(300)
    millimetre = 300 / 25.4
    painter = QPainter(writer)
    painter.setLayoutDirection(Qt.RightToLeft if arabic else Qt.LeftToRight)
    painter.setFont(QFont('Sakkal Majalla', 11) if arabic else QFont('Segoe UI', 7))
    painter.setPen(QColor('#5b6675'))
    start, end = (Qt.AlignRight, Qt.AlignLeft) if arabic else (Qt.AlignLeft, Qt.AlignRight)
    for index in range(count):
        page = index + 2
        if index:
            writer.newPage()
        chapter = [item for item in guide.outline if guide.pages[item['id']] <= page]
        title = f'{chapter[-1]["number"]}  {guide.plain(chapter[-1]["title"])}' if chapter else guide.words['contents']
        for top, first, last in ((13, guide.words['running_head'], title), (283, guide.words['running_foot'].format(version=APP_VERSION), str(page))):
            box = QRectF(MARGINS_MM[0] * millimetre, top * millimetre, TEXT_WIDTH_MM * millimetre, 6 * millimetre)
            painter.drawText(box, int(start | Qt.AlignAbsolute | Qt.AlignVCenter), first)
            painter.drawText(box, int(end | Qt.AlignAbsolute | Qt.AlignVCenter), last)
    painter.end()


def finish(guide: Guide, printed: Path, cover: Path, target: Path) -> int:
    """The cover, the running heads, the bookmarks and the properties of the document."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject, TextStringObject

    writer = PdfWriter(clone_from=printed)
    heads = printed.with_name(f'{guide.language}_heads.pdf')
    write_running_heads(guide, len(writer.pages), heads)
    for page, head in zip(writer.pages, PdfReader(heads).pages, strict=True):
        page.merge_page(head)
    writer.insert_page(PdfReader(cover).pages[0], 0)
    for chapter in guide.outline:
        parent = writer.add_outline_item(title=f'{chapter["number"]}  {guide.plain(chapter["title"])}', page_number=guide.pages[chapter['id']] - 1, is_open=False)
        for number, (identifier, title) in enumerate(chapter['sections'], 1):
            writer.add_outline_item(title=f'{chapter["number"]}.{number}  {guide.plain(title)}', page_number=guide.pages[identifier] - 1, parent=parent)
    writer.metadata = None
    writer.add_metadata({'/Title': guide.words['document_title'], '/Author': 'Oudex', '/Subject': guide.plain(guide.words['cover_subtitle']), '/Creator': 'Oudex'})
    writer.root_object[NameObject('/Lang')] = TextStringObject(guide.language)
    writer.root_object[NameObject('/PageMode')] = NameObject('/UseOutlines')
    writer.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
    writer.write(target)
    return len(writer.pages)


def take_pictures(languages: list[str], folder: Path) -> None:
    script = Path(__file__).with_name('guide_pictures.py')
    missing = [language for language in languages if not (folder / language / 'pictures.json').exists()]
    runs = [(language, subprocess.Popen([sys.executable, str(script), language, str(folder / language)])) for language in missing]
    failed = [language for language, run in runs if run.wait() != 0]
    if failed:
        raise SystemExit(f'No pictures for: {", ".join(failed)}')


def main() -> int:
    import json

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('languages', nargs='*', choices=[*USER_GUIDES, []], help='all of them when none is given')
    parser.add_argument('--pictures', type=Path)
    options = parser.parse_args()
    languages = options.languages or list(USER_GUIDES)
    with tempfile.TemporaryDirectory(prefix='oudex_guides_', ignore_cleanup_errors=True) as temporary:
        work = Path(temporary)
        folder = options.pictures or work / 'pictures'
        take_pictures(languages, folder)
        printer = Printer()
        for language in languages:
            pictures = json.loads((folder / language / 'pictures.json').read_text(encoding='utf-8'))
            guide = Guide(language, pictures, folder / language)
            printed, cover = work / f'{language}.pdf', work / f'{language}_cover.pdf'
            printer.write(guide.cover(), cover)
            for _attempt in range(4):   # until the page numbers of the contents are right
                printer.write(guide.html(), printed, MARGINS_MM)
                pages = places(printed)
                if pages == guide.pages:
                    break
                guide.pages = pages
            else:
                raise SystemExit(f'{language}: the page numbers do not settle.')
            target = ROOT / 'docs' / USER_GUIDES[language]
            count = finish(guide, printed, cover, target)
            print(f'{target.relative_to(ROOT)}: {count} pages, {len(guide.figures)} figures, {target.stat().st_size / 1e6:.1f} MB')
        del printer.page
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
