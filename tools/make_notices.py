"""Write THIRD_PARTY_NOTICES.md: the components shipped in the installer, with their licences.

usage: python tools/make_notices.py

The versions and the texts are those of the packages installed in this Python, so run it
with the one that builds the installer, each time a package has been updated.
"""
from __future__ import annotations

import sys
from importlib.metadata import Distribution, distribution
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Package, licence, address, texts to reproduce ('' when the text is already in the file).
PACKAGES = (
    ('PySide6-Fluent-Widgets', 'GPL-3.0', 'https://github.com/zhiyiYo/PyQt-Fluent-Widgets', ()),
    ('PySide6', 'LGPL-3.0', 'https://doc.qt.io/qtforpython-6/', ()),
    ('shiboken6', 'LGPL-3.0', 'https://doc.qt.io/qtforpython-6/', ()),
    ('PySideSix-Frameless-Window', 'LGPL-3.0', 'https://github.com/zhiyiYo/PyQt-Frameless-Window', ('LICENSE',)),
    ('darkdetect', 'BSD-3-Clause', 'https://github.com/albertosottile/darkdetect', ('LICENSE',)),
    ('openpyxl', 'MIT', 'https://openpyxl.readthedocs.io', ('LICENCE.rst',)),
    ('et_xmlfile', 'MIT and Python licence', 'https://foss.heptapod.net/openpyxl/et_xmlfile', ('LICENCE.rst', 'LICENCE.python')),
    ('pypdf', 'BSD-3-Clause', 'https://github.com/py-pdf/pypdf', ('LICENSE',)),
    ('cryptography', 'Apache-2.0 or BSD-3-Clause', 'https://github.com/pyca/cryptography', ('LICENSE.BSD', 'LICENSE.APACHE')),
    ('cffi', 'MIT', 'https://github.com/python-cffi/cffi', ('LICENSE',)),
    ('pillow', 'MIT-CMU', 'https://python-pillow.github.io', ('LICENSE',)),
    ('pywin32', 'PSF-2.0', 'https://github.com/mhammond/pywin32', ('win32/License.txt', 'com/License.txt')),
)

INTRODUCTION = """# Third-party notices

Oudex is distributed under the GNU General Public License, version 3 (see [LICENSE.txt](LICENSE.txt)).
The Windows installer also contains the components below. Each keeps its own licence, reproduced
further down. The GNU GPL, version 3, which also covers PySide6-Fluent-Widgets, is in LICENSE.txt.

The libraries under the GNU LGPL are separate files of the `_internal` folder of the program, which
can be replaced by another version. Their source code is at the address given for each.

This file is written by `tools/make_notices.py`.

| Component | Version | Licence | Address |
| --- | --- | --- | --- |
"""

OTHERS = """| Qt (inside PySide6) | {pyside} | LGPL-3.0, and those of [the code used in Qt](https://doc.qt.io/qt-6/licenses-used-in-qt.html) | https://code.qt.io |
| Python, with OpenSSL, SQLite, zlib, bzip2, XZ, libffi and expat | {python} | PSF-2.0, and those of its text below | https://www.python.org |
| PyInstaller (starts the program) | {pyinstaller} | GPL-2.0 with an exception for the programs that it builds | https://pyinstaller.org |
| Microsoft Visual C++ runtime | | Redistributable files of Visual Studio | https://visualstudio.microsoft.com/license-terms/ |
"""


def licence_text(package: Distribution, name: str) -> str:
    """A licence file of an installed package."""
    for file in package.files or ():
        path = file.as_posix()
        if '.dist-info/' in path and path.endswith('/' + name):
            return file.locate().read_text(encoding='utf-8', errors='replace')
    raise SystemExit(f'{package.metadata["Name"]}: no licence file named {name}')


def main() -> int:
    table, texts = [INTRODUCTION], []
    for name, licence, address, files in PACKAGES:
        package = distribution(name)
        table.append(f'| {name} | {package.version} | {licence} | {address} |\n')
        texts += [(f'{name}: {file}', licence_text(package, file)) for file in files]
    python = Path(sys.base_prefix) / 'LICENSE.txt'
    texts.append(('Python and the libraries that it contains', python.read_text(encoding='utf-8', errors='replace')))
    table.append(OTHERS.format(
        pyside=distribution('PySide6').version, python=sys.version.split()[0], pyinstaller=distribution('pyinstaller').version,
    ))
    body = ''.join(f'\n## {title}\n\n```text\n{text.strip()}\n```\n' for title, text in texts)
    (ROOT / 'THIRD_PARTY_NOTICES.md').write_text(''.join(table) + body, encoding='utf-8', newline='\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
