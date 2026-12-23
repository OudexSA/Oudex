from __future__ import annotations

__all__ = ['OudexMainWindow']


def __getattr__(name):
    if name == 'OudexMainWindow':
        from .main_window import OudexMainWindow
        return OudexMainWindow
    raise AttributeError(name)
