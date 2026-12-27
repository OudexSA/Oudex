"""Prepare a release in release/<version>.

usage: python tools/make_release.py [--sources-only]

2_PUBLIC_GitHub            the repository folder, its ZIP and the installer: nothing private
1_INTERNE_ne_pas_publier   the complete sources, the installer and the update manifest with the real
                           addresses; only made where manifest.private.json exists

The installers are built in temporary copies, so the project stays as it is. Nothing is made when a
file to publish holds a value of the private files.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from collections.abc import Iterator
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath

from openpyxl import load_workbook
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent
PUBLISHED = (
    '.gitattributes', '.github', '.gitignore', 'AGENTS.md', 'app', 'brand', 'build_installer.ps1', 'CHANGELOG.md', 'CLAUDE.md', 'docs',
    'Lancer_Oudex_Qt.bat', 'LICENSE.txt', 'main_qt.py', 'manifest.json', 'Oudex.ico', 'Oudex.iss',
    'PROJECT_MAP.md', 'README.md', 'requirements_qt.txt', 'ruff.toml', 'templates', 'tests', 'THIRD_PARTY_NOTICES.md', 'tools',
    'validate_qt_migration.py',
)
PRIVATE_MANIFEST = 'manifest.private.json'
STANDARD_TEMPLATE = 'Template_Standard'


# ----------------------------------------------------------------------
# Which files
# ----------------------------------------------------------------------
def ignore_rules(root: Path) -> list[str]:
    lines = (root / '.gitignore').read_text(encoding='utf-8').splitlines()
    return [line.strip() for line in lines if line.strip() and not line.startswith('#')]


def is_ignored(path: PurePosixPath, rules: list[str]) -> bool:
    """Like git, for the kinds of rules used here: name, folder/, /from-the-root, folder/name and !exception."""
    ignored = False
    for rule in rules:
        pattern = rule.removeprefix('!')
        folder_only, from_root, name = pattern.endswith('/'), '/' in pattern.rstrip('/'), pattern.strip('/')
        candidates = [*([] if folder_only else [path]), *list(path.parents)[:-1]]
        if any(fnmatch(str(item) if from_root else item.name, name) for item in candidates):
            ignored = not rule.startswith('!')
    return ignored


def is_private(path: PurePosixPath) -> bool:
    return '.private.' in path.name or (path.parent.name == 'templates' and path.name.startswith('Template_'))


def _files(folder: Path) -> Iterator[Path]:
    return (item for item in sorted(folder.rglob('*')) if item.is_file())


def sources(root: Path, *, private: bool) -> list[PurePosixPath]:
    rules = ignore_rules(root)
    found = []
    for name in (*PUBLISHED, *([PRIVATE_MANIFEST] if private else [])):
        item = root / name
        found += [item] if item.is_file() else _files(item)
    paths = [PurePosixPath(item.relative_to(root).as_posix()) for item in found]
    return [path for path in paths if not is_ignored(path, rules) or (private and is_private(path))]


def visible_to_git(root: Path) -> list[PurePosixPath]:
    """What `git add .` would take."""
    rules = ignore_rules(root)
    found = []
    for item in sorted(root.iterdir()):
        name = PurePosixPath(item.name)
        if item.name in {'.git', '$RECYCLE.BIN', 'System Volume Information'} or is_ignored(name / 'x' if item.is_dir() else name, rules):
            continue
        found += [item] if item.is_file() else _files(item)
    paths = [PurePosixPath(item.relative_to(root).as_posix()) for item in found]
    return [path for path in paths if not is_ignored(path, rules)]


# ----------------------------------------------------------------------
# Private values
# ----------------------------------------------------------------------
def _entries(value, key: str = '') -> Iterator[tuple[str, str]]:
    if isinstance(value, dict):
        for name, item in value.items():
            yield from _entries(item, name)
    elif isinstance(value, str):
        yield key, value


def _identifiers(text: str) -> set[str]:
    return {part for part in re.findall(r'[\w-]{20,}', text) if not part.startswith('PUT_')}


def private_values(root: Path) -> dict[str, str]:
    """What must never be published, and the private file it comes from."""
    values: dict[str, str] = {}
    manifest = root / PRIVATE_MANIFEST
    if manifest.exists():
        published = (root / 'manifest.json').read_text(encoding='utf-8-sig')
        for key, text in _entries(json.loads(manifest.read_text(encoding='utf-8-sig'))):
            for part in {text} if text and key in {'token', 'page', 'email', 'videos'} else _identifiers(text):
                if part not in published:
                    values[part] = manifest.name
    for script in (root / 'docs').glob('*.private.*'):
        published = script.with_name(script.name.replace('.private.', '.')).read_text(encoding='utf-8')
        values |= dict.fromkeys(_identifiers(script.read_text(encoding='utf-8')) - _identifiers(published), script.name)
    for description in (root / 'templates').glob('Template_*.json'):
        if description.stem == STANDARD_TEMPLATE:
            continue
        details = json.loads(description.read_text(encoding='utf-8'))
        values |= dict.fromkeys([*details.get('companies', []), *details.get('tax_ids', [])], description.name)
        workbook = load_workbook(description.with_name(details['workbook']), read_only=True)
        for sheet in workbook:
            for row in sheet.iter_rows(values_only=True):
                text = ' '.join(str(cell) for cell in row if cell is not None)
                found = [*re.findall(r'[\w.-]+@[\w.-]+', text), *re.findall(r'\d[\d ]{8,}\d', text)]
                values |= dict.fromkeys(found, details['workbook'])
        workbook.close()
    return values


def _compact(text: str) -> str:
    return re.sub(r'\s+', '', text).casefold()


def _text_of(path: Path) -> str:
    if path.suffix == '.pdf':
        document = PdfReader(path)
        return ' '.join([str(document.metadata), *(page.extract_text() for page in document.pages)])
    if path.suffix in {'.xlsx', '.zip'}:
        with zipfile.ZipFile(path) as archive:
            return ' '.join(archive.read(name).decode('utf-8', 'replace') for name in archive.namelist())
    return path.read_bytes().decode('utf-8', 'replace')


def leaks(root: Path, files: list[PurePosixPath], values: dict[str, str]) -> list[str]:
    """Spaces and capitals do not count: an account number can be printed in groups of digits."""
    searched = {_compact(value): origin for value, origin in values.items()}
    found = []
    for path in files:
        text = _compact(f'{path} {_text_of(root / path)}')
        found += [f'{path}: a value of {origin}' for value, origin in searched.items() if value in text]
    return found


# ----------------------------------------------------------------------
# Release
# ----------------------------------------------------------------------
def copy_tree(root: Path, files: list[PurePosixPath], target: Path) -> Path:
    for path in files:
        (target / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / path, target / path)
    return target


def write_zip(target: Path, root: Path, files: list[PurePosixPath], folder: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in files:
            archive.write(root / path, f'{folder}/{path}')


def sha256(path: Path) -> str:
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def published_manifest(root: Path) -> dict:
    """What the installed programs read today on the update server."""
    address = json.loads((root / PRIVATE_MANIFEST).read_text(encoding='utf-8-sig')).get('update_manifest_url')
    if not address:
        return {}
    sys.path.insert(0, str(root))
    from app.qt_ui.services import updater
    return updater.fetch_json(address)


def updated_manifest(published: dict, installer: Path, version: str, notes: str) -> dict:
    """The same manifest with the new program. The data and the other products have their entries in it: they stay."""
    program = {'version': version, 'filename': installer.name, 'sha256': sha256(installer), 'notes': notes}
    return {**published, 'app': {**published.get('app', {}), **program}}


def start_build(tree: Path) -> subprocess.Popen:
    script = ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(tree / 'build_installer.ps1')]
    with (tree.parent / f'{tree.name}.log').open('w', encoding='utf-8') as log:
        return subprocess.Popen([*script, '-ProjectRoot', str(tree), '-Python', sys.executable], stdout=log, stderr=subprocess.STDOUT)


def built_installer(tree: Path, build: subprocess.Popen) -> Path:
    if build.wait() != 0:
        raise SystemExit((tree.parent / f'{tree.name}.log').read_text(encoding='utf-8', errors='replace')[-3000:])
    return next((tree / 'installer_out').glob('*.exe'))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--sources-only', action='store_true', help='do not build the installers')
    options = parser.parse_args()

    version = json.loads((ROOT / 'manifest.json').read_text(encoding='utf-8-sig'))['app']['version']
    release = ROOT / 'release' / version
    if release.exists():
        raise SystemExit(f'{release} already exists. Move it away first.')
    found = leaks(ROOT, sources(ROOT, private=False), private_values(ROOT))
    if found:
        raise SystemExit('These files must not be published as they are:\n' + '\n'.join(found))

    with tempfile.TemporaryDirectory(prefix='oudex_release_') as temporary:
        work = Path(temporary)
        editions = {'public': '2_PUBLIC_GitHub'}
        if (ROOT / PRIVATE_MANIFEST).exists():
            editions['private'] = '1_INTERNE_ne_pas_publier'
        published = published_manifest(ROOT) if 'private' in editions and not options.sources_only else {}
        files = {kind: sources(ROOT, private=kind == 'private') for kind in editions}
        trees = {kind: copy_tree(ROOT, files[kind], work / kind) for kind in editions}
        builds = {} if options.sources_only else {kind: start_build(tree) for kind, tree in trees.items()}
        for kind, folder in editions.items():
            result = work / 'release' / folder
            name = f'Oudex_{version}_source' + ('_complete' if kind == 'private' else '')
            write_zip(result / f'{name}.zip', ROOT, files[kind], f'Oudex-{version}')
            if kind == 'public':
                copy_tree(ROOT, files[kind], result / 'Oudex')
            if builds:
                installer = Path(shutil.copy2(built_installer(trees[kind], builds[kind]), result))
                if kind == 'private' and published:   # to put on the update server, after the installer
                    notes = json.loads((ROOT / PRIVATE_MANIFEST).read_text(encoding='utf-8-sig'))['app'].get('notes', '')
                    manifest = updated_manifest(published, installer, version, notes)
                    (result / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            sums = [f'{sha256(item)}  {item.name}\n' for item in sorted(result.iterdir()) if item.is_file()]
            (result / 'SHA256SUMS.txt').write_text(''.join(sums), encoding='utf-8')
        release.parent.mkdir(exist_ok=True)
        shutil.copytree(work / 'release', release)
    for item in sorted(release.glob('*/*')):
        print(item.relative_to(ROOT), f'{item.stat().st_size:,}' if item.is_file() else f'{sum(1 for _ in _files(item))} files')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
