from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget,
)

from ..i18n import text_side
from ..palettes import paint


class MetricCard(QFrame):
    def __init__(self, title: str, value: str, subtitle: str = '', value_prefix: str = '', compact: bool = False, parent=None):
        super().__init__(parent)
        self.setObjectName('MetricCard')
        self.setProperty('compact', compact)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        # Outer horizontal layout: accent strip | content
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ── Accent strip (left vertical bar) ───────────────────────────────
        self._strip = QFrame()
        self._strip.setFixedWidth(4)
        paint(
            self._strip,
            'background: qlineargradient(x1:0,y1:0,x2:0,y2:1,'
            ' stop:0 @strip_top@, stop:0.5 @strip_middle@, stop:1 @strip_end@);'
            ' border-radius: 3px;'
            ' margin: 8px 0 8px 0;',
        )
        outer.addWidget(self._strip)

        # ── Main content ─────────────────────────────────────────────────
        content = QWidget()
        content.setObjectName('MetricCardContent')
        lay = QVBoxLayout(content)
        lay.setContentsMargins(
            8 if compact else 10,
            5 if compact else 7,
            8 if compact else 10,
            5 if compact else 7,
        )
        lay.setSpacing(1 if compact else 2)

        self.title_lbl = QLabel(title)
        self.title_lbl.setObjectName('MetricTitleCompact' if compact else 'MetricTitle')
        self.title_lbl.setWordWrap(True)
        lay.addWidget(self.title_lbl)

        self.value_row = QHBoxLayout()
        self.value_row.setContentsMargins(0, 0, 0, 0)
        self.value_row.setSpacing(6)

        self.value_prefix_lbl = QLabel(value_prefix)
        self.value_prefix_lbl.setObjectName('MetricPrefix')
        self.value_prefix_lbl.setVisible(bool(value_prefix))
        self.value_row.addWidget(self.value_prefix_lbl)

        self.value_lbl = QLabel(value)
        self.value_lbl.setObjectName('MetricValueCompact' if compact else 'MetricValue')
        self.value_lbl.setAlignment(text_side())
        self.value_row.addWidget(self.value_lbl, 1)
        lay.addLayout(self.value_row)

        self.subtitle_lbl = QLabel(subtitle)
        self.subtitle_lbl.setObjectName('MetricSubtitleCompact' if compact else 'MetricSubtitle')
        self.subtitle_lbl.setProperty('tone', 'success' if subtitle else 'muted')
        self.subtitle_lbl.setWordWrap(True)
        lay.addWidget(self.subtitle_lbl)

        outer.addWidget(content, 1)

    def set_value(self, value: str, subtitle: str = '') -> None:
        self.value_lbl.setText(value)
        self.subtitle_lbl.setText(subtitle)
        self.subtitle_lbl.setProperty('tone', 'success' if subtitle else 'muted')
        self.style().polish(self.subtitle_lbl)

    def set_value_prefix(self, value_prefix: str) -> None:
        self.value_prefix_lbl.setText(value_prefix)
        self.value_prefix_lbl.setVisible(bool(value_prefix))


class SummaryChip(QFrame):
    """A total above a list. Its name stands over its value: side by side, five of them are wider than a laptop screen."""

    def __init__(self, title: str, value: str, parent=None):
        super().__init__(parent)
        self.setObjectName('SummaryChip')
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 4, 12, 4)
        lay.setSpacing(0)
        self.title_lbl = QLabel(title)
        self.title_lbl.setObjectName('Muted')
        self.value_lbl = QLabel(value.replace(' | ', '\n'))   # one line per currency
        self.value_lbl.setObjectName('SummaryValue')
        for label in (self.title_lbl, self.value_lbl):
            label.setAlignment(text_side())
            lay.addWidget(label)


class DetailCard(QFrame):
    def __init__(self, title: str = 'Détails', parent=None):
        super().__init__(parent)
        self.setObjectName('DetailCard')
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(16, 14, 16, 14)
        self.layout_.setSpacing(8)

        title_lbl = QLabel(title)
        title_lbl.setObjectName('SectionTitle')
        self.layout_.addWidget(title_lbl)

        self.info_layout = QVBoxLayout()
        self.info_layout.setSpacing(8)
        self.layout_.addLayout(self.info_layout)
        self.layout_.addStretch(1)

    def set_rows(self, rows: list[tuple[str, str]]) -> None:
        while self.info_layout.count():
            item = self.info_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        for label, value in rows:
            row = QFrame()
            lay = QVBoxLayout(row)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(2)
            top = QLabel(label)
            top.setObjectName('Muted')
            bottom = QLabel(value)
            bottom.setWordWrap(True)
            bottom.setTextInteractionFlags(Qt.TextSelectableByMouse)
            bottom.setAlignment(text_side())
            lay.addWidget(top)
            lay.addWidget(bottom)
            self.info_layout.addWidget(row)
