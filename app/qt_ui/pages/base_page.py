from __future__ import annotations

from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout, QWidget

from ..compat import set_style
from ..i18n import manager, set_widget_direction, tr
from ..palettes import manager as palette_manager
from ..theme import build_stylesheet


class BasePage(QWidget):
    page_title = ''
    page_description = ''
    page_title_key = ''
    page_description_key = ''

    def __init__(self, repository, parent=None):
        super().__init__(parent)
        self.repository = repository
        self._i18n = manager()
        # ── Apply stylesheet directly so qfluentwidgets cannot override ──
        self.setStyleSheet(build_stylesheet())
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName('PageScrollArea')
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_content = QWidget()
        self.scroll_content.setObjectName('PageScrollContent')
        self.scroll_area.setWidget(self.scroll_content)
        outer_layout.addWidget(self.scroll_area, 1)
        self.root_layout = QVBoxLayout(self.scroll_content)
        # Proper content padding: top gives breathing room, sides/bottom standard
        self.root_layout.setContentsMargins(20, 16, 20, 16)
        self.root_layout.setSpacing(12)
        set_widget_direction(self)
        self._i18n.langChanged.connect(self._on_lang_changed)
        palette_manager().paletteChanged.connect(self._on_palette_changed)

    def translated_page_title(self) -> str:
        return tr(self.page_title_key, self.page_title) if getattr(self, 'page_title_key', '') else self.page_title

    def translated_page_description(self) -> str:
        return tr(self.page_description_key, self.page_description) if getattr(self, 'page_description_key', '') else self.page_description

    def _on_lang_changed(self, _code: str) -> None:
        set_style(self, build_stylesheet())   # the font depends on the language
        set_widget_direction(self)
        self.retranslate_ui()

    def _on_palette_changed(self, _name: str) -> None:
        set_style(self, build_stylesheet())

    def search_pages(self) -> list[BasePage]:
        """The pages whose `search_edit` receives the sidebar search."""
        return [self] if hasattr(self, 'search_edit') else []

    def retranslate_ui(self) -> None:
        return None

    def refresh(self) -> None:
        return None
