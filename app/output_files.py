"""Putting finished documents where the user asked for them."""
from __future__ import annotations

import os
import re
import shutil
from itertools import chain, count
from pathlib import Path

_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_RESERVED = {'CON', 'PRN', 'AUX', 'NUL'} | {f'{port}{n}' for port in ('COM', 'LPT') for n in range(1, 10)}


def safe_filename(text: object, default: str = 'document', limit: int = 120) -> str:
    """The text as a file name that Windows accepts, without extension."""
    stem = re.sub(r'\s+', ' ', _FORBIDDEN.sub('-', str(text or '')))[:limit].strip(' .')
    if not stem:
        return default
    return f'_{stem}' if stem.split('.')[0].strip().upper() in _RESERVED else stem


def with_extension(path: str | os.PathLike, extension: str) -> str:
    """Add the extension when the user typed a name without it."""
    path = os.path.abspath(path)
    return path if path.lower().endswith(extension.lower()) else path + extension


def free_path(path: str | os.PathLike) -> Path:
    """The path itself, or the same name followed by a number when it is taken."""
    path = Path(path)
    names = chain([path], (path.with_name(f'{path.stem}_{n}{path.suffix}') for n in count(1)))
    return next(candidate for candidate in names if not candidate.exists())


def deliver(built: str | os.PathLike, requested: str | os.PathLike) -> str:
    """Copy a finished file to the requested place and return the path it really has.

    The previous file is replaced only once the new one is complete. When another program
    keeps the previous file open, the new one is saved beside it under a numbered name.
    """
    target = Path(requested).absolute()
    target.parent.mkdir(parents=True, exist_ok=True)
    staged = target.with_name(f'~{os.getpid()}_{target.name}.part')
    try:
        shutil.copyfile(built, staged)
        try:
            os.replace(staged, target)
        except PermissionError:
            target = free_path(target)
            os.replace(staged, target)
    finally:
        staged.unlink(missing_ok=True)
    return str(target)
