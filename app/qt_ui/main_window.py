# -*- coding: utf-8 -*-
from __future__ import annotations

import pathlib
import sys
import time

from PySide6.QtCore import QEvent, QObject, QSignalBlocker, QSize, QTimer, Qt, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QPushButton, QStackedWidget, QAbstractButton,
    QScrollArea, QStatusBar, QVBoxLayout, QWidget, QMenu,
)

from app.branding import (
    APP_NAME, APP_SUBTITLE, ICON_FILENAMES, USER_GUIDES,
)
from app.logger import get_logger, log_exception
from . import palettes
from .compat import (
    HAS_FLUENT, FluentWindow, NavigationItemPosition,
    apply_theme, icon, open_local_path, set_style, show_info, show_warning,
)
from .dialogs.update_center_dialog import UpdateCenterDialog
from .i18n import available_languages, get_lang, lang_display_code, manager, set_lang, set_widget_direction, text_side, tr
from .pages.customs_page import TransitPage
from .pages.dashboard_page import DashboardPage
from .pages.debts_page import CarrierDebtsPage, ClientDebtsPage
from .pages.attachment_merge_page import AttachmentMergePage
from .pages.invoices_page import InvoicesPage
from .pages.liquidations_page import LiquidationsPage
from .pages.partner_view_page import PartnerViewPage
from .pages.partners_page import PartnersPage
from .pages.payments_page import PaymentsPage
from .pages.settings_page import SettingsPage
from .pages.shipments_page import ShipmentsPage
from .services import telemetry, updater
from .services.background import BackgroundTask
from .services.repositories import Repository
from .theme import build_stylesheet

USER_GUIDE_SUBDIR = 'docs'


def _apply_responsive_window_bounds(window, *, default_size: tuple[int, int] = (1680, 980), min_size: tuple[int, int] = (1120, 680)) -> None:
    screen = None
    try:
        screen = window.screen() or QApplication.primaryScreen()
    except Exception:
        screen = None
    available_width = 1600
    available_height = 960
    if screen is not None:
        try:
            geometry = screen.availableGeometry()
            available_width = max(int(geometry.width()), 820)
            available_height = max(int(geometry.height()), 620)
        except Exception:
            pass
    min_width = max(840, min(int(min_size[0]), available_width - 60))
    min_height = max(620, min(int(min_size[1]), available_height - 60))
    width = min(int(default_size[0]), max(min_width, available_width - 20))
    height = min(int(default_size[1]), max(min_height, available_height - 20))
    window.resize(width, height)
    window.setMinimumSize(min_width, min_height)


def _resolve_app_icon() -> str | None:
    """Resolve the app icon path for both direct run and PyInstaller bundle."""
    candidates: list[pathlib.Path] = []
    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        for name in ICON_FILENAMES:
            candidates.append(pathlib.Path(sys._MEIPASS) / name)
    if getattr(sys, 'frozen', False):
        for name in ICON_FILENAMES:
            candidates.append(pathlib.Path(sys.executable).parent / name)
    source_root = pathlib.Path(__file__).resolve().parents[2]
    for name in ICON_FILENAMES:
        candidates.append(source_root / name)
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def _resolve_user_guide_path() -> str | None:
    """The guide in the language of the interface, else another one. The files are beside the package `app`."""
    folder = pathlib.Path(__file__).resolve().parents[2] / USER_GUIDE_SUBDIR
    names = [USER_GUIDES.get(get_lang(), ''), *USER_GUIDES.values()]
    return next((str(folder / name) for name in names if name and (folder / name).is_file()), None)


def _open_user_guide(parent) -> None:
    guide = _resolve_user_guide_path()
    if not guide or not open_local_path(guide):
        show_warning(parent, tr('nav_user_guide'), tr('msg_user_guide_missing'))


def _contact_details(base_dir) -> dict[str, str]:
    """``page``, ``email`` and ``videos`` of the manifest. Without a page of its own, the program shows its GitHub project."""
    contact = updater.local_manifest_info(base_dir).get('contact') or {}
    details = {key: str(contact.get(key) or '').strip() for key in ('page', 'email', 'videos')}
    repository = updater.github_repository(base_dir)
    if repository and not details['page']:
        details['page'] = f'https://github.com/{repository}'
    return details


def _open_video_playlist(parent, address: str) -> None:
    if not QDesktopServices.openUrl(QUrl(address)):
        show_warning(parent, tr('nav_video_playlist'), tr('msg_open_link_failed'))


PAGES = [
    ('dashboard',    'nav_dashboard',      'HOME',       lambda repo, db=None: DashboardPage(repo)),
    ('partners',     'nav_referentials',   'PEOPLE',     lambda repo, db=None: PartnersPage(repo)),
    ('shipments',    'nav_shipments',      'SEND',       lambda repo, db=None: ShipmentsPage(repo)),
    ('customs',      'nav_customs',        'CUSTOMS',    lambda repo, db=None: TransitPage(repo)),
    ('liquidations', 'nav_liquidations',   'LABEL',      lambda repo, db=None: LiquidationsPage(repo)),
    ('invoices',     'nav_invoices',       'DOCUMENT',   lambda repo, db=None: InvoicesPage(repo)),
    ('payments',     'nav_payments',       'PAYMENT',    lambda repo, db=None: PaymentsPage(repo)),
    ('client_debts', 'nav_client_debts',   'BOOK_SHELF', lambda repo, db=None: ClientDebtsPage(repo)),
    ('carrier_debts','nav_carrier_debts',  'CAR',        lambda repo, db=None: CarrierDebtsPage(repo)),
    ('partner_view', 'nav_partner_view',   'PEOPLE',     lambda repo, db=None: PartnerViewPage(repo)),
    ('attachment_merge', 'nav_attachment_merge', 'DOCUMENT', lambda repo, db=None: AttachmentMergePage(repo)),
    ('settings',     'nav_admin',          'SETTING',    lambda repo, db=None: SettingsPage(repo, db)),
]


def _fi(name: str):
    ico = icon(name)
    if ico is not None:
        return ico
    for alt in ('DOCUMENT', 'HOME', 'LABEL'):
        ico = icon(alt)
        if ico is not None:
            return ico
    return None


class _LazyPageHost(QWidget):
    """The place of a page, which is created when it is first opened."""

    def __init__(self, page_key: str, title_key: str, factory, repository, db, parent=None):
        super().__init__(parent)
        self._title_key = title_key
        self._factory = factory
        self._repository = repository
        self._db = db
        self._page = None
        self.setObjectName(page_key)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)

    def ensure_page(self):
        if self._page is None:
            page = self._factory(self._repository, self._db)
            page.setObjectName(f'{self.objectName()}_page')
            self._layout.addWidget(page)
            self._page = page
        return self._page

    def open(self, search: str) -> None:
        """Bring the page up to date before it is shown. A new page has just loaded its data."""
        new = self._page is None
        page = self.ensure_page()
        if search:
            self.set_search(search)
        if search or not new:
            page.refresh()

    def set_search(self, text: str) -> None:
        """Write the sidebar search into the page, which follows it at its next refresh."""
        for page in self._page.search_pages() if self._page is not None else ():
            with QSignalBlocker(page.search_edit):
                page.search_edit.setText(text)

    def refresh(self) -> None:
        if self._page is not None:
            self._page.refresh()

    def translated_page_title(self) -> str:
        return self._page.translated_page_title() if self._page is not None else tr(self._title_key)


class _PageWindow:
    """What both main windows do with their pages and with the sidebar search."""

    _search_text = ''
    _page_widgets: list[_LazyPageHost]

    def current_page(self) -> _LazyPageHost:
        raise NotImplementedError

    def _on_search_changed(self, text: str) -> None:
        self._search_text = text.strip()
        for host in self._page_widgets:
            host.set_search(self._search_text)
        self.current_page().refresh()   # the other pages follow when they are opened

    def refresh_current_page(self) -> None:
        host = self.current_page()
        host.refresh()
        show_info(host, host.translated_page_title(), tr('status_reloaded'))

    def refresh_all_pages(self) -> None:
        """After the whole data has been replaced. One page that fails does not keep the others from loading."""
        for host in self._page_widgets:
            try:
                host.refresh()
            except Exception as exc:
                log_exception(f'Page {host.objectName()} could not be reloaded', exc)


# ─────────────────────────────────────────────────────────────────────────────
#  Permanent hamburger / collapse-toggle killer
# ─────────────────────────────────────────────────────────────────────────────
def _run_later(owner: QObject, method, *delays_ms: int) -> None:
    """Dropped with its owner: a window can be closed before its last adjustments."""
    for delay in delays_ms:
        QTimer.singleShot(delay, owner, method)


def _open_language_menu(anchor, on_change) -> None:
    if anchor is None:
        return
    menu = QMenu(anchor)
    current = get_lang()
    for code, label in available_languages():
        act = menu.addAction(f'{code.upper()} - {label}')
        act.setCheckable(True)
        act.setChecked(code == current)
        act.triggered.connect(lambda checked=False, c=code: on_change(c))
    menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))


class _ExternalLinkLabel(QLabel):
    def __init__(self, text: str = '', url: str = '', parent=None):
        super().__init__(text, parent)
        self._url = url
        if url:
            self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._url:
            try:
                QDesktopServices.openUrl(QUrl(self._url))
                event.accept()
                return
            except Exception:
                pass
        super().mouseReleaseEvent(event)


class _HamburgerKiller(QObject):
    """
    EventFilter installed on the Fluent navigation toggle button.
    Intercepts every Show/ShowToParent event and forces the widget
    back to hidden with zero size — permanently, with no timers.
    """
    def eventFilter(self, obj, event) -> bool:
        if event.type() in (QEvent.Show, QEvent.ShowToParent):
            try:
                obj.setFixedSize(0, 0)
                obj.hide()
            except Exception:
                pass
            return True
        return super().eventFilter(obj, event)


def _ensure_widget_visible_in_scroll_area(widget) -> None:
    parent = widget.parentWidget() if widget is not None else None
    while parent is not None:
        if isinstance(parent, QScrollArea):
            try:
                parent.ensureWidgetVisible(widget, 0, 28)
            except Exception:
                pass
            return
        parent = parent.parentWidget()


def _collect_sidebar_focus_targets(root, excluded: list[QAbstractButton] | None = None) -> list[QAbstractButton]:
    if root is None:
        return []
    excluded_ids = {id(btn) for btn in (excluded or []) if btn is not None}
    buttons: list[QAbstractButton] = []
    for btn in root.findChildren(QAbstractButton):
        if btn is None or id(btn) in excluded_ids:
            continue
        try:
            if not btn.isVisible() or not btn.isEnabled():
                continue
        except Exception:
            continue
        try:
            if btn.parentWidget() is not None and isinstance(btn.parentWidget(), QMenu):
                continue
        except Exception:
            pass
        try:
            geo = btn.geometry()
            if geo.height() < 24 or geo.width() < 28:
                continue
            text = ''
            if hasattr(btn, 'text'):
                try:
                    text = str(btn.text() or '').strip()
                except Exception:
                    text = ''
            if not text and geo.width() < 96:
                continue
        except Exception:
            continue
        buttons.append(btn)
    buttons.sort(key=lambda btn: (
        btn.mapToGlobal(btn.rect().topLeft()).y(),
        btn.mapToGlobal(btn.rect().topLeft()).x(),
    ))
    return buttons


class _SidebarKeyNavigator(QObject):
    def __init__(self, owner):
        super().__init__(owner)
        self._owner = owner

    def eventFilter(self, obj, event) -> bool:
        if event.type() != QEvent.KeyPress:
            return super().eventFilter(obj, event)
        key = event.key()
        if key not in (Qt.Key_Up, Qt.Key_Down, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            return super().eventFilter(obj, event)
        targets = list(getattr(self._owner, '_sidebar_key_targets', []) or [])
        if not targets:
            return super().eventFilter(obj, event)
        if key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            try:
                if hasattr(obj, 'click'):
                    obj.click()
                    return True
            except Exception:
                return False
            return super().eventFilter(obj, event)
        try:
            current_index = targets.index(obj)
        except ValueError:
            current_index = -1
        if key == Qt.Key_Up:
            next_index = len(targets) - 1 if current_index <= 0 else current_index - 1
        else:
            next_index = 0 if current_index < 0 or current_index >= len(targets) - 1 else current_index + 1
        target = targets[next_index]
        try:
            target.setFocus(Qt.TabFocusReason)
            _ensure_widget_visible_in_scroll_area(target)
        except Exception:
            pass
        return True


def _refresh_sidebar_keyboard_navigation(window, root, excluded: list[QAbstractButton] | None = None) -> None:
    if root is None:
        return
    navigator = getattr(window, '_sidebar_key_navigator', None)
    if navigator is None:
        navigator = _SidebarKeyNavigator(window)
        window._sidebar_key_navigator = navigator
    previous_targets = list(getattr(window, '_sidebar_key_targets', []) or [])
    for btn in previous_targets:
        try:
            btn.removeEventFilter(navigator)
        except Exception:
            pass
    targets = _collect_sidebar_focus_targets(root, excluded=excluded)
    for btn in targets:
        try:
            btn.setFocusPolicy(Qt.StrongFocus)
            btn.installEventFilter(navigator)
        except Exception:
            pass
    window._sidebar_key_targets = targets


class _StartupUpdateCheck(QObject):
    """Looks for updates once after the start and shows them. Without a connection it tries again later."""

    FIRST_CHECK_MS = 1200
    RETRY_MS = 45_000
    WINDOW_OPEN_MS = 5_000

    def __init__(self, window):
        super().__init__(window)
        self._window = window
        self._task: BackgroundTask | None = None
        self._updates: dict | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._next_step)
        self._timer.start(self.FIRST_CHECK_MS)

    def stop(self) -> None:
        self._timer.stop()
        if self._task is not None:
            self._task.cancel()

    def _next_step(self) -> None:
        if self._updates is None:
            self._ask_server()
            return
        open_window = QApplication.activeModalWidget()
        if open_window is None:
            dialog = UpdateCenterDialog(self._window.db, self._window, initial_result=self._updates, startup_prompt=True)
            dialog.finished.connect(dialog.deleteLater)
            dialog.open()
        elif not isinstance(open_window, UpdateCenterDialog):
            self._timer.start(self.WINDOW_OPEN_MS)   # not in front of a form that is being filled in

    def _ask_server(self) -> None:
        base_dir = self._window.db.base_dir

        def check(_report) -> dict:
            try:
                return updater.check_updates(base_dir)
            except TimeoutError:
                return {'status': 'unreachable'}

        self._task = BackgroundTask(check)
        self._task.succeeded.connect(self._on_answer)
        self._task.failed.connect(self._on_failure)
        self._task.start()

    def _on_answer(self, result: dict) -> None:
        if result['status'] == 'unreachable':
            self._timer.start(self.RETRY_MS)
        elif result['status'] == 'updates':
            self._updates = result
            self._next_step()

    def _on_failure(self, message: str) -> None:
        get_logger().warning('Update check at start: %s', message)


def _schedule_startup_update_check(window) -> None:
    if window._startup_update_check is None:
        window._startup_update_check = _StartupUpdateCheck(window)


def _schedule_startup_telemetry(window, delay_ms: int = 2200) -> None:
    if getattr(window, '_startup_telemetry_scheduled', False):
        return
    window._startup_telemetry_scheduled = True

    def _send() -> None:
        if not window.isVisible():
            QTimer.singleShot(500, window, _send)
            return
        try:
            window._telemetry_session_started_at = int(time.time())
            telemetry.queue_startup_heartbeat(window.db)
        except Exception:
            pass

    QTimer.singleShot(max(0, int(delay_ms)), window, _send)


def _notify_shutdown_telemetry(window) -> None:
    try:
        telemetry.send_shutdown_event(
            window.db,
            started_at=getattr(window, '_telemetry_session_started_at', 0),
        )
    except Exception:
        pass


# ─────────────────────────────────────────────────────────────────────────────
#  Sidebar global search bar
# ─────────────────────────────────────────────────────────────────────────────
class _SidebarSearch(QWidget):
    """
    Persistent search bar in the sidebar.
    Expanded  → 🔍 label + QLineEdit
    Collapsed → 🔍 icon button only
    """

    def __init__(self, on_changed, parent=None):
        super().__init__(parent)
        self._cb = on_changed

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Collapsed state: icon only
        self._btn = QPushButton('🔍')
        self._btn.setObjectName('SearchIconBtn')
        self._btn.setFixedSize(36, 34)
        self._btn.setToolTip(tr('nav_search_tooltip'))
        self._btn.hide()
        root.addWidget(self._btn, 0, Qt.AlignHCenter)

        # Expanded state: row with icon + input
        self._bar = QWidget()
        bl = QHBoxLayout(self._bar)
        bl.setContentsMargins(8, 4, 8, 4)
        bl.setSpacing(6)

        lbl = QLabel('🔍')
        lbl.setFixedWidth(18)
        palettes.paint(lbl, 'color:@sidebar_muted@; font-size:11pt;')
        bl.addWidget(lbl)

        self._edit = QLineEdit()
        self._edit.setObjectName('SidebarSearchEdit')
        self._edit.setPlaceholderText(tr('nav_search_placeholder'))
        self._edit.setClearButtonEnabled(True)
        self._edit.textChanged.connect(self._cb)
        bl.addWidget(self._edit, 1)

        root.addWidget(self._bar)

    def sizeHint(self) -> QSize:
        return QSize(220, 44)

    def minimumSizeHint(self) -> QSize:
        return QSize(36, 44)

    def text(self) -> str:
        return self._edit.text()

    def setCompacted(self, c: bool):
        self._bar.setVisible(not c)
        self._btn.setVisible(c)

    def setExpanded(self, e: bool):
        self.setCompacted(not e)

    # Required by qfluentwidgets NavigationWidget bridge
    def retranslate_ui(self):
        self._btn.setToolTip(tr('nav_search_tooltip'))
        self._edit.setPlaceholderText(tr('nav_search_placeholder'))

    def setSelected(self, _):
        pass


# ─────────────────────────────────────────────────────────────────────────────
#  Developer info widget for sidebar
# ─────────────────────────────────────────────────────────────────────────────
class _Mark(QWidget):
    """The panda of the program, drawn at the density of the screen it is on."""

    def __init__(self, height: int, parent=None):
        super().__init__(parent)
        self._picture = QPixmap(str(pathlib.Path(__file__).with_name('assets') / 'mark.png'))   # made by tools/make_brand.py
        self.setFixedSize(round(height * self._picture.width() / max(1, self._picture.height())), height)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def paintEvent(self, _event):
        density = self.devicePixelRatioF()
        picture = self._picture.scaled((self.size().toSizeF() * density).toSize(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        picture.setDevicePixelRatio(density)
        QPainter(self).drawPixmap(0, 0, picture)


class _AppIdentity(QWidget):
    """Icon, name and purpose of the program at the top of the sidebar."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('AppIdentity')
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 8, 8, 12)
        row.setSpacing(10)
        self.mark = _Mark(58)
        row.addWidget(self.mark, 0, Qt.AlignVCenter)
        lay = QVBoxLayout()
        lay.setSpacing(0)
        row.addLayout(lay, 1)

        self.title = QLabel(APP_NAME)
        self.title.setObjectName('AppTitle')
        self.title.setWordWrap(False)
        lay.addWidget(self.title)

        self.subtitle = QLabel()
        self.subtitle.setObjectName('AppSubtitle')
        self.subtitle.setWordWrap(True)
        self.subtitle.setMinimumWidth(158)   # its width in the sidebar, from which Qt finds the number of lines
        lay.addWidget(self.subtitle)

        self.retranslate_ui()

    def retranslate_ui(self):
        self.title.setText(APP_NAME)
        self.title.setAlignment(text_side())
        self.subtitle.setText(tr('app_subtitle', APP_SUBTITLE))

    def setCompacted(self, compacted: bool):
        self.setVisible(not compacted)

    def setExpanded(self, expanded: bool):
        self.setCompacted(not expanded)

    def setSelected(self, _):
        pass


class _DevInfo(QWidget):
    """The author, and an address: e-mail or project page. Hidden when the sidebar is collapsed."""

    def __init__(self, contact: dict[str, str], parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 4, 8, 1)
        lay.setSpacing(0)

        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        palettes.paint(sep, 'background:@divider@; max-height:1px; margin-bottom:1px;')
        lay.addWidget(sep)

        self.name = _ExternalLinkLabel(tr('dev_info_by'), contact['page'])
        name = self.name
        palettes.paint(name, 'font-size:8.5pt; font-weight:600; color:@sidebar_text@; padding-top:1px;')
        name.setWordWrap(False)
        lay.addWidget(name)

        email = contact['email']
        self.address = _ExternalLinkLabel(email or contact['page'].removeprefix('https://'), f'mailto:{email}' if email else contact['page'])
        palettes.paint(self.address, 'font-size:8.5pt; color:@sidebar_muted@; padding-bottom:1px;')
        lay.addWidget(self.address)
        self.address.setHidden(not self.address.text())
        self.retranslate_ui()

    def setCompacted(self, c: bool):
        self.setVisible(not c)

    def setExpanded(self, e: bool):
        self.setCompacted(not e)

    def retranslate_ui(self):
        self.name.setText(tr('dev_info_by'))
        for label in (self.name, self.address):
            label.setAlignment(text_side())

    def setSelected(self, _):
        pass


class _SidebarBottomTools(QWidget):
    """Compact bottom group shown without an inner scrollbar."""

    def __init__(self, *widgets, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(1)
        for widget in widgets:
            if widget is not None:
                if isinstance(widget, QAbstractButton):
                    widget.setFixedHeight(32)
                lay.addWidget(widget)

    def setCompacted(self, compacted: bool):
        self.setVisible(not compacted)

    def setExpanded(self, expanded: bool):
        self.setCompacted(not expanded)

    def setSelected(self, _):
        pass


# ─────────────────────────────────────────────────────────────────────────────
#  FLUENT BRANCH
# ─────────────────────────────────────────────────────────────────────────────
if HAS_FLUENT and FluentWindow is not None and NavigationItemPosition is not None:

    class OudexMainWindow(_PageWindow, FluentWindow):
        def __init__(self, db):
            super().__init__()
            self.db = db
            self.repository = Repository(db)
            self._i18n = manager()
            self._startup_update_check = None
            self._startup_telemetry_scheduled = False
            apply_theme(QApplication.instance(), dark=True)
            # Apply to QApplication so ALL dialogs and windows inherit the stylesheet
            QApplication.instance().setStyleSheet(build_stylesheet())
            self.setStyleSheet(build_stylesheet())
            self.setWindowTitle(APP_NAME)
            try:
                from PySide6.QtGui import QIcon as _QI
                _ico_path = _resolve_app_icon()
                if _ico_path:
                    self.setWindowIcon(_QI(_ico_path))
            except Exception:
                pass
            _apply_responsive_window_bounds(self)
            self._page_widgets = []
            self._page_map = {}
            self._i18n.langChanged.connect(self._on_lang_changed)
            palettes.manager().paletteChanged.connect(self._on_palette_changed)
            self._hamburger_killers: list = []  # keep EventFilter refs alive

            TOP = NavigationItemPosition.TOP
            PAGE_LIST = NavigationItemPosition.SCROLL   # gives way on a small screen, so that the bottom stays visible
            BOTTOM = NavigationItemPosition.BOTTOM

            # ── Product identity ──────────────────────────────────────────
            self._app_identity = _AppIdentity()
            try:
                self.navigationInterface.addWidget('app_identity', self._app_identity, position=TOP)
            except Exception:
                try:
                    panel = self.navigationInterface.panel
                    tl = panel.topLayout
                    tl.insertWidget(0, self._app_identity)
                except Exception:
                    pass

            # ── Enregistrer ─────────────────────────
            try:
                from qfluentwidgets import NavigationPushButton
                _save_ico = _fi('SAVE') or _fi('DOCUMENT') or _fi('HOME')
                if _save_ico:
                    _save = NavigationPushButton(_save_ico, tr('nav_save'), False)
                    _save.clicked.connect(self._save_active_context)
                    self._save_nav_btn = _save
                    self.navigationInterface.addWidget('save_action', _save, position=TOP)
            except Exception:
                pass


            # ── Sidebar search — injected via addWidget API ───────────────
            self._page_nav_keys = {}
            partners_key, partners_title, partners_icon_name, partners_factory = PAGES[1]
            partners_page = _LazyPageHost(partners_key, partners_title, partners_factory, self.repository, self.db)
            self._page_widgets.append(partners_page)
            self._page_map[partners_key] = partners_page
            self.addSubInterface(partners_page, _fi(partners_icon_name), tr(partners_title), TOP)
            self._page_nav_keys[partners_key] = partners_title

            self._sidebar_search = _SidebarSearch(self._on_search_changed)
            _search_injected = False
            try:
                self.navigationInterface.addWidget('global_search', self._sidebar_search, position=TOP)
                _search_injected = True
            except Exception:
                pass

            # Fallback: inject directly into the panel's topLayout
            if not _search_injected:
                try:
                    panel = self.navigationInterface.panel
                    tl = panel.topLayout
                    tl.insertWidget(tl.count(), self._sidebar_search)
                except Exception:
                    pass

            # ── Nav pages ─────────────────────────────────────────────────
            for key, title, icon_name, factory in PAGES[:-1]:
                if key == partners_key:
                    continue
                page = _LazyPageHost(key, title, factory, self.repository, self.db)
                self._page_widgets.append(page)
                self._page_map[key] = page
                self.addSubInterface(page, _fi(icon_name), tr(title), PAGE_LIST)
                self._page_nav_keys[key] = title

            # ── Sidebar utility widgets ───────────────────────────────────
            self._guide_nav_btn = None
            self._lang_nav_btn = None
            self._video_nav_btn = None
            try:
                from qfluentwidgets import NavigationPushButton
                lang_icon = _fi('LANGUAGE') or _fi('SETTING') or _fi('DOCUMENT')
                if lang_icon:
                    self._lang_nav_btn = NavigationPushButton(lang_icon, tr('nav_language', code=lang_display_code()), False)
                    self._lang_nav_btn.clicked.connect(lambda: _open_language_menu(self._lang_nav_btn, self._change_language))
            except Exception:
                self._lang_nav_btn = None

            try:
                from qfluentwidgets import NavigationPushButton
                guide_icon = _fi('DOCUMENT') or _fi('BOOK_SHELF') or _fi('HOME')
                if guide_icon:
                    self._guide_nav_btn = NavigationPushButton(guide_icon, tr('nav_user_guide'), False)
                    self._guide_nav_btn.clicked.connect(lambda: _open_user_guide(self))
            except Exception:
                self._guide_nav_btn = None

            contact = _contact_details(db.base_dir)
            try:
                from qfluentwidgets import NavigationPushButton
                video_icon = _fi('BOOK_SHELF') or _fi('DOCUMENT') or _fi('HOME')
                if video_icon and contact['videos']:
                    self._video_nav_btn = NavigationPushButton(video_icon, tr('nav_video_playlist'), False)
                    self._video_nav_btn.clicked.connect(lambda: _open_video_playlist(self, contact['videos']))
            except Exception:
                self._video_nav_btn = None

            self._dev_info = _DevInfo(contact)
            self._sidebar_bottom_tools = _SidebarBottomTools(self._lang_nav_btn, self._guide_nav_btn, self._video_nav_btn, self._dev_info)

            # ── Administration ────────────────────────────────────────────
            s_page = _LazyPageHost(PAGES[-1][0], PAGES[-1][1], PAGES[-1][3], self.repository, self.db)
            self._page_widgets.append(s_page)
            self._page_map[PAGES[-1][0]] = s_page
            try:
                self.navigationInterface.addWidget('sidebar_bottom_tools', self._sidebar_bottom_tools, position=BOTTOM)
            except Exception:
                try:
                    panel = self.navigationInterface.panel
                    bottom_layout = getattr(panel, 'bottomLayout', None)
                    if bottom_layout is not None:
                        bottom_layout.addWidget(self._sidebar_bottom_tools)
                except Exception:
                    pass
            self.addSubInterface(s_page, _fi(PAGES[-1][2]), tr(PAGES[-1][1]), BOTTOM)
            self._page_nav_keys[PAGES[-1][0]] = PAGES[-1][1]

            self._setup_sidebar()
            self._refresh_sidebar_keyboard_navigation()
            _run_later(self, self._align_window_title, 0, 120)

            self.stackedWidget.currentChanged.connect(self._on_visible_page_changed)
            self.switchTo(self._page_map['dashboard'])
            # This window has no menu bar to hold the shortcuts.
            QShortcut(QKeySequence('F5'), self).activated.connect(self.refresh_current_page)
            QShortcut(QKeySequence('Ctrl+Q'), self).activated.connect(self.close)
            set_widget_direction(self)

        def _setup_sidebar(self):
            """
            Lock the sidebar permanently open, unify backgrounds, remove all borders.
            """
            try:
                self.navigationInterface.setExpandWidth(240)
            except Exception:
                pass
            # On a small screen the list of pages is cut: its scroll bar must not wait for the mouse.
            try:
                from qfluentwidgets.components.widgets.scroll_bar import ScrollBarHandleDisplayMode
                bar = self.navigationInterface.panel.scrollArea.scrollDelagate.vScrollBar
                bar.setHandleDisplayMode(ScrollBarHandleDisplayMode.ALWAYS)
            except Exception:
                pass
            # ── Tighten vertical spacing between nav items ──────────────────
            try:
                panel = self.navigationInterface.panel
                for layout_attr in ('vBoxLayout', 'scrollLayout', 'topLayout'):
                    lay = getattr(panel, layout_attr, None)
                    if lay is not None:
                        lay.setSpacing(1)
            except Exception:
                pass
            try:
                self.navigationInterface.panel.vBoxLayout.setSpacing(1)
            except Exception:
                pass
            try:
                self.navigationInterface.setCollapsible(False)
            except Exception:
                pass
            try:
                from qfluentwidgets import NavigationDisplayMode
                self.navigationInterface.setDisplayMode(NavigationDisplayMode.EXPAND)
            except Exception:
                pass
            # Belt-and-suspenders: revert any COMPACT regression
            try:
                from qfluentwidgets import NavigationDisplayMode

                def _keep_open(mode):
                    if mode == NavigationDisplayMode.COMPACT:
                        try:
                            self.navigationInterface.setCollapsible(False)
                        except Exception:
                            pass
                        try:
                            self.navigationInterface.setDisplayMode(NavigationDisplayMode.EXPAND)
                        except Exception:
                            pass
                        _run_later(self, self._install_sidebar_save_button, 50)

                self.navigationInterface.displayModeChanged.connect(_keep_open)
            except Exception:
                pass
            self._sidebar_search.setCompacted(False)
            try:
                self._app_identity.setCompacted(False)
            except Exception:
                pass
            self._dev_info.setCompacted(False)
            try:
                self._sidebar_bottom_tools.setCompacted(False)
            except Exception:
                pass
            # Run hamburger killer + theme unification at multiple time points
            _run_later(self, self._install_sidebar_save_button, 0, 80, 200, 450, 900)
            _run_later(self, self._refresh_sidebar_keyboard_navigation, 0, 140, 380, 720)
            _run_later(self, self._apply_unified_theme, 0, 120, 350, 700)

        def _align_window_title(self):
            # The product identity is shown in the sidebar. Keep the internal
            # window title for Windows/taskbar, but hide the duplicated Fluent
            # title text and icon from the custom title bar.
            try:
                title_bar = getattr(self, 'titleBar', None)
                if title_bar is None:
                    return
                label = getattr(title_bar, 'titleLabel', None)
                if label is not None:
                    try:
                        label.setText('')
                    except Exception:
                        pass
                    try:
                        label.hide()
                    except Exception:
                        pass
                for child in title_bar.findChildren(QLabel):
                    try:
                        text = child.text() if hasattr(child, 'text') else ''
                        is_title = child.objectName() == 'titleLabel' or text == APP_NAME
                        pixmap = child.pixmap() if hasattr(child, 'pixmap') else None
                        is_icon = not text and pixmap is not None and not pixmap.isNull()
                        if is_title or is_icon:
                            child.setVisible(False)
                    except Exception:
                        pass
            except Exception:
                pass


        def _find_sidebar_toggle_buttons(self):
            candidates = []
            for btn in self.navigationInterface.findChildren(QAbstractButton):
                try:
                    if getattr(self, '_save_nav_btn', None) is btn:
                        continue
                    geo = btn.geometry()
                    name = (btn.objectName() or '').lower()
                    tip = (btn.toolTip() or '').lower()
                    txt = (btn.text() or '').strip().lower()
                    cls = btn.__class__.__name__.lower()
                    score = 0
                    if geo.x() <= 72 and geo.y() <= 96 and geo.width() <= 52 and geo.height() <= 52:
                        score += 5
                    if any(k in name for k in ('menu', 'expand', 'collapse', 'fold', 'navigation', 'hamburger')):
                        score += 5
                    if any(k in tip for k in ('menu', 'expand', 'collapse', 'navigation')):
                        score += 4
                    if 'toolbutton' in cls or 'button' in cls:
                        score += 1
                    if txt in ('', 'menu'):
                        score += 2
                    if score >= 4:
                        candidates.append(btn)
                except Exception:
                    continue
            return candidates

        def _install_sidebar_save_button(self):
            """
            Permanently destroy the hamburger toggle button by:
            1. Setting its size to 0 and hiding it.
            2. Installing a _HamburgerKiller EventFilter so it can never re-appear.
            3. Adding top margin to compensate for the removed button space.
            """
            # Try direct attribute first (most reliable)
            try:
                panel = self.navigationInterface.panel
                if hasattr(panel, 'menuButton'):
                    btn = panel.menuButton
                    btn.setFixedSize(0, 0)
                    btn.hide()
                    btn.setEnabled(False)
                    already = any(
                        isinstance(f, _HamburgerKiller) and f.parent() is btn
                        for f in self._hamburger_killers
                    )
                    if not already:
                        killer = _HamburgerKiller(btn)
                        btn.installEventFilter(killer)
                        self._hamburger_killers.append(killer)
            except Exception:
                pass
            # Fallback: score-based search
            for btn in self._find_sidebar_toggle_buttons():
                try:
                    btn.setFixedSize(0, 0)
                    btn.hide()
                    btn.setEnabled(False)
                    already = any(
                        isinstance(f, _HamburgerKiller) and f.parent() is btn
                        for f in self._hamburger_killers
                    )
                    if not already:
                        killer = _HamburgerKiller(btn)
                        btn.installEventFilter(killer)
                        self._hamburger_killers.append(killer)
                except Exception:
                    pass
            # Add top margin to the panel layout to fill the space left by the button
            try:
                panel = self.navigationInterface.panel
                # Try multiple layout attributes that qfluentwidgets may use
                for layout_attr in ('vBoxLayout', 'scrollLayout', 'topLayout', 'layout'):
                    lay = getattr(panel, layout_attr, None)
                    if lay is None and layout_attr == 'layout':
                        lay = panel.layout()
                    if lay is not None:
                        m = lay.contentsMargins()
                        # Need ~50px top to push items down to align with content area
                        if m.top() < 46:
                            lay.setContentsMargins(m.left(), 50, m.right(), m.bottom())
                        break
            except Exception:
                pass

        def _apply_unified_theme(self):
            """
            Force a unified background on the Fluent navigation panel:
            - The pages and the sidebar each have the colour of the palette, without a line between them
            - Remove right-border separator line
            All done via Qt palette + direct stylesheet on internal widgets
            so qfluentwidgets' own CSS cannot override it.
            """
            BG, SIDEBAR = palettes.current().window, palettes.current().sidebar
            from PySide6.QtGui import QPalette, QColor
            from PySide6.QtWidgets import QFrame

            bg_color, side_color = QColor(BG), QColor(SIDEBAR)

            # 1. Force window background
            try:
                pal = self.palette()
                pal.setColor(QPalette.Window, bg_color)
                self.setPalette(pal)
                self.setAutoFillBackground(True)
            except Exception:
                pass

            # 2. Force navigationInterface background
            try:
                ni = self.navigationInterface
                pal = ni.palette()
                pal.setColor(QPalette.Window, side_color)
                pal.setColor(QPalette.Base,   side_color)
                ni.setPalette(pal)
                ni.setAutoFillBackground(True)
            except Exception:
                pass

            # 3. Force the actual panel background + remove its border
            try:
                panel = self.navigationInterface.panel
                pal = panel.palette()
                pal.setColor(QPalette.Window, side_color)
                pal.setColor(QPalette.Base,   side_color)
                panel.setPalette(pal)
                panel.setAutoFillBackground(True)
                # Direct inline stylesheet overrides qfluentwidgets internal CSS
                set_style(panel, f'background-color: {SIDEBAR}; border: none; border-right: none;')
            except Exception:
                pass

            # 4. Find and hide the 1-px right-border separator widget if it exists
            #    qfluentwidgets sometimes places a thin QFrame or QLabel as separator
            try:
                panel = self.navigationInterface.panel
                for child in panel.findChildren(QFrame):
                    if isinstance(child, QScrollArea):   # the list of pages
                        continue
                    try:
                        w, h = child.width(), child.height()
                        # A 1-px vertical separator: very thin but tall
                        if w <= 2 and h > 40:
                            child.hide()
                            child.setFixedWidth(0)
                        # A 1-px horizontal separator used as divider
                        if h <= 2 and w > 40:
                            child.hide()
                            child.setFixedHeight(0)
                    except Exception:
                        pass
            except Exception:
                pass

            # 5. Also force background on any QScrollArea inside the panel
            try:
                from PySide6.QtWidgets import QAbstractScrollArea
                panel = self.navigationInterface.panel
                for child in panel.findChildren(QAbstractScrollArea):
                    try:
                        pal = child.palette()
                        pal.setColor(QPalette.Window, side_color)
                        pal.setColor(QPalette.Base,   side_color)
                        child.setPalette(pal)
                        child.setAutoFillBackground(True)
                        child.viewport().setAutoFillBackground(True)
                        vpal = child.viewport().palette()
                        vpal.setColor(QPalette.Window, side_color)
                        vpal.setColor(QPalette.Base,   side_color)
                        child.viewport().setPalette(vpal)
                    except Exception:
                        pass
            except Exception:
                pass

            # 6. Force the stackedWidget (content area) background to BG
            #    so there is NO intermediate color between sidebar and cards
            try:
                sw = self.stackedWidget
                pal = sw.palette()
                pal.setColor(QPalette.Window, bg_color)
                pal.setColor(QPalette.Base,   bg_color)
                sw.setPalette(pal)
                sw.setAutoFillBackground(True)
                set_style(sw, f'background-color: {BG}; border: none;')
            except Exception:
                pass

            # 7. Force background on every immediate child QWidget of stackedWidget
            try:
                from PySide6.QtWidgets import QStackedWidget
                for sw in self.findChildren(QStackedWidget):
                    try:
                        pal = sw.palette()
                        pal.setColor(QPalette.Window, bg_color)
                        pal.setColor(QPalette.Base,   bg_color)
                        sw.setPalette(pal)
                        sw.setAutoFillBackground(True)
                    except Exception:
                        pass
            except Exception:
                pass

            # 8. The buttons of the title bar are drawn on the background of the pages
            try:
                text = QColor(palettes.current().text)
                for name in ('minBtn', 'maxBtn', 'closeBtn'):
                    button = getattr(self.titleBar, name)
                    button.setNormalColor(text)
                    if name != 'closeBtn':   # that one turns red
                        button.setHoverColor(text)
                        button.setPressedColor(text)
            except Exception:
                pass

        def _refresh_sidebar_keyboard_navigation(self):
            excluded = []
            try:
                excluded.extend(self._find_sidebar_toggle_buttons())
            except Exception:
                pass
            _refresh_sidebar_keyboard_navigation(self, getattr(self, 'navigationInterface', None), excluded=excluded)

        def _save_active_context(self):
            # Each window that can be saved has its own button and keeps this one out of reach.
            show_warning(self.current_page(), tr('nav_save'), tr('status_no_active_editor'))

        def _change_language(self, code: str):
            set_lang(code)

        def _update_fluent_nav_texts(self):
            ni = getattr(self, 'navigationInterface', None)
            if ni is None:
                return
            # Update custom widgets first
            for attr in ('_save_nav_btn', '_lang_nav_btn', '_guide_nav_btn', '_video_nav_btn', '_sidebar_search', '_app_identity', '_dev_info'):
                w = getattr(self, attr, None)
                if w is None:
                    continue
                try:
                    if hasattr(w, 'setText') and attr in ('_save_nav_btn', '_lang_nav_btn', '_guide_nav_btn', '_video_nav_btn'):
                        if attr == '_save_nav_btn':
                            w.setText(tr('nav_save'))
                        elif attr == '_guide_nav_btn':
                            w.setText(tr('nav_user_guide'))
                        elif attr == '_video_nav_btn':
                            w.setText(tr('nav_video_playlist'))
                        else:
                            w.setText(tr('nav_language', code=lang_display_code()))
                    elif hasattr(w, 'retranslate_ui'):
                        w.retranslate_ui()
                except Exception:
                    pass
            # Best-effort update of page nav labels if qfluentwidgets exposes them
            page_keys = getattr(self, '_page_nav_keys', {}) or {}
            for page_key, tr_key in page_keys.items():
                for getter_name in ('widget', 'getWidget', 'routeWidget'):
                    getter = getattr(ni, getter_name, None)
                    if not callable(getter):
                        continue
                    try:
                        item = getter(page_key)
                    except Exception:
                        item = None
                    if item is not None:
                        try:
                            if hasattr(item, 'setText'):
                                item.setText(tr(tr_key))
                        except Exception:
                            pass
                        try:
                            if hasattr(item, 'setToolTip'):
                                item.setToolTip(tr(tr_key))
                        except Exception:
                            pass
                        break

        def _retranslate_ui(self):
            stylesheet = build_stylesheet()   # the font depends on the language
            set_style(QApplication.instance(), stylesheet)
            set_style(self, stylesheet)
            set_widget_direction(self)
            self._update_fluent_nav_texts()

        def _flush_visual_refresh(self):
            """Lay out and paint again: some widgets keep their old side after a change of direction."""
            for widget in (self, self.current_page(), self.navigationInterface):
                if widget.layout() is not None:
                    widget.layout().activate()
                widget.style().unpolish(widget)
                widget.style().polish(widget)
                widget.updateGeometry()
                widget.repaint()
            if self.windowHandle() is not None:
                self.windowHandle().requestUpdate()

        def _refresh_native_frame(self):
            """Force Windows to repaint the custom Fluent title bar after RTL/LTR switches."""
            try:
                size = self.size()
            except Exception:
                return
            if size.width() <= 0 or size.height() <= 0:
                return
            try:
                self.setUpdatesEnabled(False)
            except Exception:
                pass
            try:
                self.resize(size.width() + 1, size.height())
                self.resize(size.width(), size.height())
            except Exception:
                pass
            finally:
                try:
                    self.setUpdatesEnabled(True)
                except Exception:
                    pass
            try:
                self.update()
                self.repaint()
            except Exception:
                pass

        def _on_lang_changed(self, _code: str):
            self._retranslate_ui()
            _run_later(self, self._flush_visual_refresh, 0, 40)
            _run_later(self, self._align_window_title, 60)
            _run_later(self, self._refresh_native_frame, 80)

        def _on_palette_changed(self, _name: str):
            apply_theme(QApplication.instance(), dark=True)
            self._retranslate_ui()
            self._apply_unified_theme()
            _run_later(self, self._flush_visual_refresh, 0)
            _run_later(self, self._apply_unified_theme, 60)

        def _on_visible_page_changed(self, _index: int) -> None:
            self.current_page().open(self._search_text)

        def current_page(self) -> _LazyPageHost:
            return self.stackedWidget.currentWidget()

        def showEvent(self, event):
            super().showEvent(event)
            _schedule_startup_update_check(self)
            _schedule_startup_telemetry(self)
            _run_later(self, self._install_sidebar_save_button, 0, 100, 300, 600)
            _run_later(self, self._refresh_sidebar_keyboard_navigation, 0, 120, 320, 650)
            _run_later(self, self._align_window_title, 0, 120)
            _run_later(self, self._apply_unified_theme, 0, 150, 400)

        def resizeEvent(self, event):
            super().resizeEvent(event)
            try:
                self._install_sidebar_save_button()
            except Exception:
                pass
            try:
                self._align_window_title()
            except Exception:
                pass
            try:
                self._apply_unified_theme()
            except Exception:
                pass

        def closeEvent(self, event):
            if self._startup_update_check is not None:
                self._startup_update_check.stop()
            _notify_shutdown_telemetry(self)
            super().closeEvent(event)


# ─────────────────────────────────────────────────────────────────────────────
#  PURE QT FALLBACK
# ─────────────────────────────────────────────────────────────────────────────
else:
    class NavButton(QPushButton):
        def __init__(self, text: str, icon_name: str = '', parent=None):
            super().__init__(text, parent)
            self.setObjectName('NavButton')
            self.setCursor(Qt.PointingHandCursor)
            self.setCheckable(True)
            self.setProperty('active', False)
            ico = _fi(icon_name)
            if ico is not None:
                try:
                    self.setIcon(ico.icon() if hasattr(ico, 'icon') else ico)
                except Exception:
                    pass

        def set_active(self, active: bool):
            self.setChecked(active)
            self.setProperty('active', active)
            self.style().unpolish(self)
            self.style().polish(self)


    class OudexMainWindow(_PageWindow, QMainWindow):
        def __init__(self, db):
            super().__init__()
            self.db = db
            self.repository = Repository(db)
            self._i18n = manager()
            self._startup_update_check = None
            self._startup_telemetry_scheduled = False
            self._i18n.langChanged.connect(self._on_lang_changed)
            palettes.manager().paletteChanged.connect(self._on_palette_changed)
            self.setWindowTitle(APP_NAME)
            try:
                from PySide6.QtGui import QIcon as _QI
                _ico_path = _resolve_app_icon()
                if _ico_path:
                    self.setWindowIcon(_QI(_ico_path))
            except Exception:
                pass
            _apply_responsive_window_bounds(self)
            apply_theme(QApplication.instance(), dark=True)
            QApplication.instance().setStyleSheet(build_stylesheet())
            self.setStyleSheet(build_stylesheet())

            root = QWidget()
            root.setObjectName('RootWidget')
            self.setCentralWidget(root)
            main = QHBoxLayout(root)
            main.setContentsMargins(0, 0, 0, 0)
            main.setSpacing(0)

            # ── Sidebar (fixed 240px) ─────────────────────────────────────
            self.sidebar = QFrame()
            self.sidebar.setObjectName('SideBar')
            self.sidebar.setFixedWidth(240)
            main.addWidget(self.sidebar)

            sidebar_root = QVBoxLayout(self.sidebar)
            sidebar_root.setContentsMargins(0, 0, 0, 0)
            sidebar_root.setSpacing(0)
            self.sidebar_scroll = QScrollArea(self.sidebar)
            self.sidebar_scroll.setObjectName('SidebarScrollArea')
            self.sidebar_scroll.setWidgetResizable(True)
            self.sidebar_scroll.setFrameShape(QFrame.NoFrame)
            self.sidebar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.sidebar_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            sidebar_root.addWidget(self.sidebar_scroll, 1)

            self.sidebar_content = QWidget()
            self.sidebar_scroll.setWidget(self.sidebar_content)
            side = QVBoxLayout(self.sidebar_content)
            side.setContentsMargins(10, 16, 10, 14)
            side.setSpacing(3)

            # App title
            self.identity = _AppIdentity()
            side.addWidget(self.identity)

            # ── Global search ───────────────────
            self._sidebar_search = _SidebarSearch(self._on_search_changed)
            side.addWidget(self._sidebar_search)

            side.addSpacing(4)

            # ── Nav pages (all except Administration) ─────────────────────
            self.nav_buttons: list[NavButton] = []
            self.stack = QStackedWidget()
            self._page_widgets = []
            self._page_map = {}

            self._page_nav_keys = {}
            for index, (_key, title, icon_name, factory) in enumerate(PAGES[:-1]):
                btn = NavButton(tr(title), icon_name)
                btn.setProperty('nav_key', title)
                btn.clicked.connect(lambda checked=False, i=index: self.set_page(i))
                btn.setFixedHeight(34)
                side.addWidget(btn)
                self.nav_buttons.append(btn)
                self._page_nav_keys[_key] = title
                page = _LazyPageHost(_key, title, factory, self.repository, self.db)
                self._page_widgets.append(page)
                self._page_map[_key] = page
                self.stack.addWidget(page)

            try:
                partners_btn = self.nav_buttons[1]
                side.removeWidget(partners_btn)
                side.removeWidget(self._sidebar_search)
                side.insertWidget(2, partners_btn)
                side.insertWidget(3, self._sidebar_search)
            except Exception:
                pass

            self._lang_nav_btn = NavButton(tr('nav_language', code=lang_display_code()), 'LANGUAGE')
            self._lang_nav_btn.clicked.connect(lambda checked=False: _open_language_menu(self._lang_nav_btn, self._change_language))
            self._lang_nav_btn.setFixedHeight(34)
            side.addWidget(self._lang_nav_btn)

            self._guide_nav_btn = NavButton(tr('nav_user_guide'), 'DOCUMENT')
            self._guide_nav_btn.clicked.connect(lambda checked=False: _open_user_guide(self))
            self._guide_nav_btn.setFixedHeight(34)
            side.addWidget(self._guide_nav_btn)

            contact = _contact_details(db.base_dir)
            self._video_nav_btn = NavButton(tr('nav_video_playlist'), 'BOOK_SHELF')
            self._video_nav_btn.clicked.connect(lambda checked=False: _open_video_playlist(self, contact['videos']))
            self._video_nav_btn.setFixedHeight(34)
            self._video_nav_btn.setHidden(not contact['videos'])
            side.addWidget(self._video_nav_btn)

            # ── Developer info above Administration ───────────────────────
            self._dev_info = _DevInfo(contact)
            side.addWidget(self._dev_info)

            # ── Administration ────────────────────────────────────────────
            last_idx = len(PAGES) - 1
            _key, title, icon_name, factory = PAGES[last_idx]
            btn_adm = NavButton(tr(title), icon_name)
            btn_adm.setProperty('nav_key', title)
            btn_adm.clicked.connect(lambda checked=False, i=last_idx: self.set_page(i))
            btn_adm.setFixedHeight(34)
            side.addWidget(btn_adm)
            self.nav_buttons.append(btn_adm)
            adm_page = _LazyPageHost(_key, title, factory, self.repository, self.db)
            self._page_widgets.append(adm_page)
            self._page_map[_key] = adm_page
            self.stack.addWidget(adm_page)
            side.addStretch(1)

            # ── Content area ──────────────────────────────────────────────
            body = QWidget()
            body_layout = QVBoxLayout(body)
            body_layout.setContentsMargins(0, 0, 0, 0)
            body_layout.setSpacing(0)
            main.addWidget(body, 1)

            # Top bar (title + buttons)
            top_bar = QFrame()
            top_bar.setObjectName('TopBar')
            top_bar.setFixedHeight(50)
            tl = QHBoxLayout(top_bar)
            tl.setContentsMargins(20, 0, 16, 0)
            tl.setSpacing(10)
            self.page_title_lbl = QLabel(tr('nav_dashboard'))
            self.page_title_lbl.setObjectName('PageTitle')
            tl.addWidget(self.page_title_lbl, 1)
            self.btn_upd = QPushButton(tr('btn_check_updates_top'))
            btn_upd = self.btn_upd
            btn_upd.setObjectName('TopBarBtn')
            btn_upd.setFixedHeight(32)
            btn_upd.clicked.connect(self.open_update_center)
            tl.addWidget(btn_upd)
            self.btn_ref = QPushButton(tr('btn_refresh_top'))
            btn_ref = self.btn_ref
            btn_ref.setObjectName('TopBarBtn')
            btn_ref.setFixedHeight(32)
            btn_ref.clicked.connect(self.refresh_current_page)
            tl.addWidget(btn_ref)

            body_layout.addWidget(top_bar)
            body_layout.addWidget(self.stack, 1)

            self._build_menu()
            status = QStatusBar()
            status.showMessage(tr('status_ready'))
            self.setStatusBar(status)
            set_widget_direction(self)
            self.set_page(0)
            self._refresh_sidebar_keyboard_navigation()

        def showEvent(self, event):
            super().showEvent(event)
            _schedule_startup_update_check(self)
            _schedule_startup_telemetry(self)
            _run_later(self, self._refresh_sidebar_keyboard_navigation, 0, 120, 320)

        def closeEvent(self, event):
            if self._startup_update_check is not None:
                self._startup_update_check.stop()
            _notify_shutdown_telemetry(self)
            super().closeEvent(event)

        def _refresh_sidebar_keyboard_navigation(self):
            _refresh_sidebar_keyboard_navigation(self, getattr(self, 'sidebar_content', None))

        def _change_language(self, code: str):
            set_lang(code)

        def _retranslate_ui(self):
            stylesheet = build_stylesheet()   # the font depends on the language
            set_style(QApplication.instance(), stylesheet)
            set_style(self, stylesheet)
            set_widget_direction(self)
            self._sidebar_search.retranslate_ui()
            self._dev_info.retranslate_ui()
            self._lang_nav_btn.setText(tr('nav_language', code=lang_display_code()))
            self._guide_nav_btn.setText(tr('nav_user_guide'))
            self._video_nav_btn.setText(tr('nav_video_playlist'))
            self.identity.retranslate_ui()
            self.btn_upd.setText(tr('btn_check_updates_top'))
            self.btn_ref.setText(tr('btn_refresh_top'))
            for button, (_key, title_key, _icon, _factory) in zip(self.nav_buttons, PAGES):
                button.setText(tr(title_key))
            self.menuBar().clear()
            self._build_menu()
            self.statusBar().showMessage(tr('status_ready'))
            self.page_title_lbl.setText(self.current_page().translated_page_title())

        def _on_lang_changed(self, _code: str):
            self._retranslate_ui()

        def _on_palette_changed(self, _name: str):
            self._retranslate_ui()

        def current_page(self) -> _LazyPageHost:
            return self.stack.currentWidget()

        def set_page(self, index: int):
            self.stack.setCurrentIndex(index)
            for i, btn in enumerate(self.nav_buttons):
                btn.set_active(i == index)
            host = self._page_widgets[index]
            self.page_title_lbl.setText(tr(PAGES[index][1]))
            host.open(self._search_text)
            self.page_title_lbl.setText(host.translated_page_title())
            self.statusBar().showMessage(tr('status_section', name=host.translated_page_title()), 3000)

        def open_update_center(self):
            dialog = UpdateCenterDialog(self.db, self)
            dialog.exec()
            dialog.deleteLater()

        def _build_menu(self):
            menu = self.menuBar().addMenu(tr('menu_application'))
            for lbl, fn, sc in [
                (tr('menu_refresh_f5'),       self.refresh_current_page, 'F5'),
                (tr('menu_update_center'), self.open_update_center,   ''),
            ]:
                a = QAction(lbl, self)
                if sc:
                    a.setShortcut(sc)
                a.triggered.connect(fn)
                menu.addAction(a)
            menu.addSeparator()
            q = QAction(tr('menu_quit'), self)
            q.setShortcut('Ctrl+Q')
            q.triggered.connect(self.close)
            menu.addAction(q)
