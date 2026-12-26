"""A small speech bubble next to the mascot: JellyTimer says a short sentence, then it goes away (or on click)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .theme import pixmap, tokens

MASCOT_SIZE = 56
TAIL = 10


class _Bubble(QWidget):
    def __init__(self, text_label: QLabel) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(TAIL + 12, 8, 12, 8)
        layout.addWidget(text_label)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = QRectF(TAIL + 0.5, 0.5, self.width() - TAIL - 1, self.height() - 1)
        path = QPainterPath()
        path.addRoundedRect(body, 14, 14)
        tail_y = min(self.height() - 18.0, 30.0)
        path.addPolygon(QPolygonF([QPointF(TAIL + 1, tail_y - 7), QPointF(0.5, tail_y), QPointF(TAIL + 1, tail_y + 7)]))
        painter.setBrush(QColor(2, 28, 50, 240))
        painter.setPen(QPen(QColor(tokens("text.accent")), 1.2))
        painter.drawPath(path.simplified())


class SpeechBubble(QWidget):
    """Overlay anchored at the bottom left of its parent. ``say`` shows it for a few seconds."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.hide()
        self.mascot = QLabel()
        picture = pixmap("branding", "mascot-notification.png").scaled(
            MASCOT_SIZE * 2,
            MASCOT_SIZE * 2,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        picture.setDevicePixelRatio(2)
        self.mascot.setPixmap(picture)
        self.mascot.setFixedSize(MASCOT_SIZE, MASCOT_SIZE)
        self.text = QLabel()
        self.text.setTextFormat(Qt.TextFormat.PlainText)  # the toast may carry a user-chosen name
        self.text.setWordWrap(True)
        self.text.setMinimumWidth(1)
        self.text.setStyleSheet("background: transparent;")
        self.bubble = _Bubble(self.text)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.mascot, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(self.bubble, 1)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def say(self, text: str, bottom: int, ms: int | None = None) -> None:
        """``bottom`` is the y of the line the bubble sits on (the top of the tab bar)."""
        self.text.setText(text)
        self.place(bottom)
        self.show()
        self.raise_()
        self._timer.start(ms or min(9000, 3500 + 45 * len(text)))

    def place(self, bottom: int) -> None:
        width = max(220, self.parentWidget().width() - 24)
        self.setFixedWidth(width)
        self.layout().activate()
        height = max(MASCOT_SIZE, self.layout().totalHeightForWidth(width))
        self.setFixedHeight(height)
        self.move(12, bottom - height - 6)

    def mousePressEvent(self, _event) -> None:  # noqa: N802
        self._timer.stop()
        self.hide()
