"""Side drawer that slides in from the right edge: the secondary sections ("Plus")."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QFrame, QPushButton, QVBoxLayout, QWidget

from .theme import nav_icon, style_title, tokens, tr
from .widgets import label

PANEL_WIDTH = 230

Scene = Callable[[QPainter, int, int], None]


class _Panel(QFrame):
    """The drawer's panel: a window onto the main window's own background, so the sea carries on behind it."""

    def __init__(self, drawer: Drawer) -> None:
        super().__init__(drawer)
        self._drawer = drawer

    def paintEvent(self, event) -> None:  # noqa: N802
        scene = self._drawer.scene()
        window = self._drawer.parentWidget()
        if scene is None or window is None:
            super().paintEvent(event)  # plain night-blue, see the stylesheet
            return
        painter = QPainter(self)
        origin = self.mapTo(window, self.rect().topLeft())
        painter.translate(-origin.x(), -origin.y())
        painter.fillRect(0, 0, window.width(), window.height(), QColor(tokens("surface.window")))
        scene(painter, window.width(), window.height())
        painter.resetTransform()
        painter.fillRect(self.rect(), QColor(0, 20, 38, 110))  # keeps the labels readable and sets it apart
        painter.fillRect(0, 0, 1, self.height(), QColor(tokens("border.panel")))


class Drawer(QWidget):
    """Covers the area below the title bar with a dim layer; a click on the layer (or Escape) closes it."""

    changed = Signal()  # opened or closed, however it happened (button, click on the layer, Escape, a section picked)

    def __init__(self, parent: QWidget, entries: list[tuple[str, str]], on_pick,
                 scene: Callable[[], Scene | None] = lambda: None) -> None:  # fmt: skip
        super().__init__(parent)
        self.scene = scene  # the window's background drawing, or None to keep the plain panel
        self.hide()
        self.panel = _Panel(self)
        self.panel.setObjectName("drawer")
        self.panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(self.panel)
        layout.setContentsMargins(12, 14, 12, 14)
        layout.setSpacing(6)
        heading = label(tr("Plus"))
        style_title(heading, 20)
        layout.addWidget(heading)
        self.buttons: dict[str, QPushButton] = {}
        for key, text in entries:
            b = QPushButton(text)
            b.setProperty("role", "drawer")
            b.setIcon(nav_icon(key))
            b.setIconSize(QSize(26, 26))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: (self.close_drawer(), on_pick(k)))
            self.buttons[key] = b
            layout.addWidget(b)
        layout.addStretch(1)
        self.anim = QPropertyAnimation(self.panel, b"pos", self)
        self.anim.setDuration(180)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.anim.finished.connect(self._settled)
        self._opening = False

    def is_open(self) -> bool:
        return self.isVisible() and self._opening

    def fit(self, rect: QRect) -> None:
        """Called by the window whenever its size changes."""
        self.setGeometry(rect)
        width = min(PANEL_WIDTH, max(160, int(rect.width() * 0.7)))
        self.panel.setGeometry(rect.width() - width if self._opening else rect.width(), 0, width, rect.height())

    def open_drawer(self, area: QRect) -> None:
        self._opening = True
        self.fit(area)
        self.panel.move(self.width(), 0)
        self.show()
        self.raise_()
        self.setFocus()
        self._slide(QPoint(self.width() - self.panel.width(), 0))
        self.changed.emit()

    def close_drawer(self) -> None:
        if not self._opening:
            return
        self._opening = False
        self._slide(QPoint(self.width(), 0))
        self.changed.emit()

    def _slide(self, end: QPoint) -> None:
        self.anim.stop()
        self.anim.setStartValue(self.panel.pos())
        self.anim.setEndValue(end)
        self.anim.start()

    def _settled(self) -> None:
        if not self._opening:
            self.hide()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 10, 20, 120))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if not self.panel.geometry().contains(event.position().toPoint()):
            self.close_drawer()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close_drawer()
        else:
            super().keyPressEvent(event)
