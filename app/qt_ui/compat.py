from __future__ import annotations

from collections.abc import Sequence
from contextlib import contextmanager
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QLabel,
    QMainWindow,
    QWidget,
)

from app.logger import get_logger

from .i18n import tr
from .palettes import current

HAS_FLUENT = False
IS_DARK = True

try:
    from qfluentwidgets import (
        ComboBox as FluentComboBox,
        FluentIcon,
        FluentWindow,
        InfoBar,
        InfoBarPosition,
        LineEdit,
        NavigationItemPosition,
        PrimaryPushButton,
        PushButton as FluentPushButton,
        SearchLineEdit,
        Theme,
        setTheme,
        setThemeColor,
    )
    HAS_FLUENT = True
except Exception as exc:
    get_logger().warning('PySide6-Fluent-Widgets could not be loaded, the plain window is used: %s', exc)
    FluentComboBox = QComboBox
    LineEdit = QLineEdit
    SearchLineEdit = QLineEdit
    PrimaryPushButton = QPushButton
    FluentPushButton = QPushButton
    FluentIcon = None
    FluentWindow = QMainWindow
    NavigationItemPosition = None
    InfoBar = None
    InfoBarPosition = None
    Theme = None
    def setTheme(_theme):
        return None
    def setThemeColor(_color):
        return None

CardWidget = QFrame
BodyLabel = QLabel
CaptionLabel = QLabel
StrongBodyLabel = QLabel
SubtitleLabel = QLabel
TitleLabel = QLabel
ComboBox = FluentComboBox
PushButton = FluentPushButton

_LAST_EXPORT_DIR_KEY = 'ui_last_export_dir'
_LAST_ATTACHMENT_EXPORT_DIR_KEY = 'ui_last_attachment_export_dir'
_PROBLEMS_SHOWN = 15


def _settings_db(obj):
    if obj is None:
        return None
    if hasattr(obj, 'get_setting') and hasattr(obj, 'set_setting'):
        return obj
    repo = getattr(obj, 'repository', None)
    if repo is not None:
        db = getattr(repo, 'db', None)
        if db is not None and hasattr(db, 'get_setting') and hasattr(db, 'set_setting'):
            return db
    db = getattr(obj, 'db', None)
    if db is not None and hasattr(db, 'get_setting') and hasattr(db, 'set_setting'):
        return db
    return None


def last_export_dir(obj, fallback: str = '') -> str:
    db = _settings_db(obj)
    path = ''
    try:
        if db is not None:
            path = str(db.get_setting(_LAST_EXPORT_DIR_KEY, '') or '').strip()
    except Exception:
        path = ''
    if path and Path(path).is_dir():
        return path
    if fallback:
        return str(fallback)
    try:
        if db is not None and hasattr(db, 'storage_root'):
            return str(db.storage_root('export_root'))
    except Exception:
        pass
    return str(Path.home())


def export_start_path(obj, suggested_name: str, fallback_dir: str = '') -> str:
    return str(Path(last_export_dir(obj, fallback_dir)) / str(suggested_name or 'export'))


def remember_export_path(obj, selected_path: str) -> None:
    db = _settings_db(obj)
    if db is None:
        return
    text = str(selected_path or '').strip()
    if not text:
        return
    path = Path(text)
    target_dir = path if path.is_dir() else path.parent
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    try:
        db.set_setting(_LAST_EXPORT_DIR_KEY, str(target_dir))
    except Exception:
        pass


def last_attachment_export_dir(obj, fallback: str = '') -> str:
    db = _settings_db(obj)
    path = ''
    try:
        if db is not None:
            path = str(db.get_setting(_LAST_ATTACHMENT_EXPORT_DIR_KEY, '') or '').strip()
    except Exception:
        path = ''
    if path:
        try:
            candidate = Path(path)
            if candidate.exists():
                return str(candidate)
            parent = candidate.parent
            if parent and parent.exists():
                return str(parent)
        except Exception:
            return path
    generic = last_export_dir(obj, fallback)
    try:
        generic_path = Path(generic)
        if generic_path.exists() and db is not None:
            db.set_setting(_LAST_ATTACHMENT_EXPORT_DIR_KEY, str(generic_path))
            return str(generic_path)
    except Exception:
        pass
    return generic


def remember_attachment_export_path(obj, selected_path: str) -> None:
    db = _settings_db(obj)
    if db is None:
        return
    text = str(selected_path or '').strip()
    if not text:
        return
    path = Path(text)
    target_dir = path if path.is_dir() else path.parent
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    try:
        db.set_setting(_LAST_ATTACHMENT_EXPORT_DIR_KEY, str(target_dir))
    except Exception:
        pass


def apply_theme(app: QApplication, dark: bool = True) -> None:
    global IS_DARK
    IS_DARK = dark
    if HAS_FLUENT and Theme is not None:
        setTheme(Theme.DARK if dark else Theme.LIGHT)
        try:
            setThemeColor(current().accent)
        except Exception:
            pass
    app.setStyle('Fusion')


def set_style(target: QApplication | QWidget, stylesheet: str) -> None:
    """Qt styles every child widget again each time a style sheet is set, even the same one."""
    if target.styleSheet() != stylesheet:
        target.setStyleSheet(stylesheet)


_CUSTOM_ICON_MAP = {
    'HOME': 'home.svg',
    'PEOPLE': 'people.svg',
    'SEND': 'send.svg',
    'CUSTOMS': 'customs.svg',
    'DOCUMENT': 'document.svg',
    'LABEL': 'label.svg',
    'PAYMENT': 'payment.svg',
    'BOOK_SHELF': 'bookshelf.svg',
    'CAR': 'car.svg',
    'SETTING': 'setting.svg',
    'SAVE': 'save.svg',
    'LANGUAGE': 'language.svg',
}


def _custom_icon(name: str):
    svg_name = _CUSTOM_ICON_MAP.get((name or '').upper())
    if not svg_name:
        return None
    p = Path(__file__).resolve().parent / 'assets' / 'icons' / svg_name
    if not p.exists():
        return None
    return QIcon(str(p))


def icon(name: str):
    custom = _custom_icon(name)
    if custom is not None:
        return custom
    if not HAS_FLUENT or FluentIcon is None:
        return None
    return getattr(FluentIcon, name, None)


def _infobar(kind: str, parent, title: str, content: str, duration: int):
    if HAS_FLUENT and InfoBar is not None and InfoBarPosition is not None and parent is not None:
        try:
            fn = getattr(InfoBar, kind)
            fn(
                title=title,
                content=content,
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP_RIGHT,
                duration=duration,
                parent=parent,
            )
            return True
        except Exception:
            pass
    return False


def show_info(parent, title: str, content: str) -> None:
    if not _infobar('success', parent, title, content, 2500):
        QMessageBox.information(parent, title, content)


def show_warning(parent, title: str, content: str) -> None:
    if not _infobar('warning', parent, title, content, max(3000, 60 * len(content))):
        QMessageBox.warning(parent, title, content)


def show_error(parent, title: str, content: str) -> None:
    # Long enough to read the reason of a refusal; the bar can also be closed by hand.
    if not _infobar('error', parent, title, content, max(4000, 90 * len(content))):
        QMessageBox.critical(parent, title, content)


def show_result(parent, title: str, message: str, problems: Sequence[str] = ()) -> None:
    """The end of an export. What could not be done stays on screen until the user closes it."""
    if not problems:
        show_info(parent, title, message)
        return
    lines = [message, '', *problems[:_PROBLEMS_SHOWN]]
    if len(problems) > _PROBLEMS_SHOWN:
        lines.append(tr('msg_more_problems', count=len(problems) - _PROBLEMS_SHOWN))
    QMessageBox.warning(parent, title, '\n'.join(lines))


@contextmanager
def wait_cursor():
    """For the long jobs that run in the window itself, because they use its database connection."""
    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        yield
    finally:
        QApplication.restoreOverrideCursor()


def is_dark() -> bool:
    return IS_DARK


# What Windows would run instead of showing it.
PROGRAM_SUFFIXES = frozenset(
    '.appref-ms .bat .chm .cmd .com .cpl .exe .hta .inf .jar .js .jse .lnk .msc .msi .msix .msp .pif .ps1 .reg .scf .scr '
    '.settingcontent-ms .url .vb .vbe .vbs .wsf .wsh'.split()
)


def open_attachment(parent: QWidget, path: str | Path | None) -> None:
    """Show an attachment with the program that Windows has for it. A program is never started from here."""
    file = Path(str(path or ''))
    if not file.is_file():
        show_error(parent, tr('msg_attachment_title'), tr('msg_file_missing'))
    elif Path(file.name.rstrip(' .')).suffix.lower() in PROGRAM_SUFFIXES:   # Windows ignores these last characters
        show_error(parent, tr('msg_attachment_title'), tr('msg_attachment_is_program', name=file.name))
    elif not open_local_path(file):
        show_error(parent, tr('msg_attachment_title'), tr('msg_attachment_open_failed', name=file.name))


def open_local_path(path: str | Path) -> bool:
    text = str(path or '').strip()
    if not text:
        return False
    try:
        candidate = Path(text)
    except Exception:
        return False
    try:
        return bool(QDesktopServices.openUrl(QUrl.fromLocalFile(str(candidate))))
    except Exception:
        return False
