"""Page scaffolding shared by the nine sections."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QBoxLayout, QFrame, QLayout, QScrollArea, QVBoxLayout, QWidget

from ..theme import style_title
from ..widgets import label


def clear_layout(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item is None:
            continue
        if (widget := item.widget()) is not None:
            widget.deleteLater()
        elif (child := item.layout()) is not None:
            clear_layout(child)


class KeyedRows:
    """Keeps one row widget per key in a layout: rows are created once and updated in place (no flicker)."""

    def __init__(self, layout: QBoxLayout, make: Callable[[str, Any], tuple[QWidget, Callable[[Any], None]]]) -> None:
        self.layout, self.make = layout, make
        self.rows: dict[str, tuple[QWidget, Callable[[Any], None]]] = {}

    def sync(self, items: list[tuple[str, Any]]) -> None:
        wanted = {key for key, _ in items}
        for key in [k for k in self.rows if k not in wanted]:
            widget, _ = self.rows.pop(key)
            self.layout.removeWidget(widget)
            widget.deleteLater()
        for index, (key, data) in enumerate(items):
            if key not in self.rows:
                widget, update = self.make(key, data)
                self.rows[key] = (widget, update)
                self.layout.insertWidget(index, widget)
            widget, update = self.rows[key]
            if self.layout.indexOf(widget) != index:  # an edited item may have moved
                self.layout.removeWidget(widget)
                self.layout.insertWidget(index, widget)
            update(data)

    def clear(self) -> None:
        self.sync([])


class Page(QWidget):
    """Title, subtitle and a scrolling column. ``on_show`` rebuilds static content, ``update_live`` runs every tick."""

    key = ""

    def __init__(self, ctx: Any, title: str, subtitle: str = "") -> None:
        super().__init__()
        self.ctx, self.service = ctx, ctx.service
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)
        if title:
            heading = label(title)
            style_title(heading, 24)
            heading.setToolTip(subtitle)  # shortcut: the subtitle is a tooltip, a phone-sized window has no room for it
            heading.setAccessibleName(title)
            outer.addWidget(heading)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # everything flows top to bottom
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.content = QWidget()
        self.col = QVBoxLayout(self.content)
        self.col.setContentsMargins(0, 2, 6, 8)
        self.col.setSpacing(10)
        scroll.setWidget(self.content)
        outer.addWidget(scroll, 1)

    def finish(self) -> None:
        self.col.addStretch(1)

    def on_show(self) -> None:  # pragma: no cover - overridden
        pass

    def update_live(self) -> None:  # pragma: no cover - overridden
        pass
