"""One timeline for a sound: its waveform, with two draggable lines marking where the played part starts and ends."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from .theme import tokens, tr

GRAB = 12  # px around a line where a click grabs it
MIN_GAP_MS = 100


class ClipEditor(QWidget):
    changed = Signal(int, int)  # start_ms, end_ms

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(110)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self._peaks: list[float] | None = None
        self.duration_ms = 1000
        self.start_ms, self.end_ms = 0, 1000
        self._drag: str | None = None
        self._playhead: float | None = None  # 0..1 of the timeline while a preview runs

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(320, 110)

    def set_sound(self, peaks: list[float] | None, duration_ms: int, start_ms: int, end_ms: int) -> None:
        self._peaks = peaks
        self.duration_ms = max(1, duration_ms)
        self.start_ms = max(0, min(start_ms, self.duration_ms - MIN_GAP_MS))
        self.end_ms = min(self.duration_ms, end_ms) if end_ms else self.duration_ms
        self.update()

    def set_playhead(self, ms: int | None) -> None:
        self._playhead = None if ms is None else max(0.0, min(1.0, ms / self.duration_ms))
        self.update()

    def clip(self) -> tuple[int, int]:
        return self.start_ms, self.end_ms

    # --- geometry -------------------------------------------------------------------------------------------
    def _x(self, ms: int) -> float:
        return GRAB / 2 + ms / self.duration_ms * (self.width() - GRAB)

    def _ms(self, x: float) -> int:
        return int((x - GRAB / 2) / max(1, self.width() - GRAB) * self.duration_ms)

    # --- mouse ----------------------------------------------------------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        x = event.position().x()
        near_start, near_end = abs(x - self._x(self.start_ms)), abs(x - self._x(self.end_ms))
        if min(near_start, near_end) <= GRAB * 2:
            self._drag = "start" if near_start <= near_end else "end"
        else:  # a click elsewhere moves the closest line there
            self._drag = "start" if x < (self._x(self.start_ms) + self._x(self.end_ms)) / 2 else "end"
            self._move(x)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            self._move(event.position().x())

    def mouseReleaseEvent(self, _event) -> None:  # noqa: N802
        self._drag = None

    def _move(self, x: float) -> None:
        ms = max(0, min(self.duration_ms, self._ms(x)))
        if self._drag == "start":
            self.start_ms = min(ms, self.end_ms - MIN_GAP_MS)
        else:
            self.end_ms = max(ms, self.start_ms + MIN_GAP_MS)
        self.start_ms, self.end_ms = max(0, self.start_ms), min(self.duration_ms, self.end_ms)
        self.update()
        self.changed.emit(self.start_ms, self.end_ms)

    # --- painting -------------------------------------------------------------------------------------------
    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        painter.setBrush(QColor(2, 20, 38, 200))
        painter.setPen(QPen(QColor(tokens("border.panel")), 1))
        painter.drawRoundedRect(rect, 8, 8)
        mid, half = self.height() / 2, self.height() / 2 - 10
        left, right = self._x(self.start_ms), self._x(self.end_ms)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(38, 214, 255, 38))  # the played part
        painter.drawRect(QRectF(left, 4, right - left, self.height() - 8))
        if self._peaks:
            count = len(self._peaks)
            step = (self.width() - GRAB) / count
            for i, value in enumerate(self._peaks):
                x = GRAB / 2 + i * step
                inside = left <= x <= right
                painter.setBrush(QColor(tokens("text.accent")) if inside else QColor(90, 120, 150))
                h = max(1.5, value * half)
                painter.drawRoundedRect(QRectF(x, mid - h, max(1.0, step - 1), 2 * h), 1, 1)
        else:
            painter.setBrush(QColor(90, 120, 150))
            painter.drawRect(QRectF(GRAB / 2, mid - 1, self.width() - GRAB, 2))
            painter.setPen(QColor(tokens("text.secondary")))
            painter.drawText(rect.adjusted(0, 6, 0, 0), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                             tr("Pas de forme d'onde pour ce format"))  # fmt: skip
        for x, color in ((left, "#5fe3a1"), (right, "#ff6b81")):
            painter.setPen(QPen(QColor(color), 3))
            painter.drawLine(int(x), 4, int(x), self.height() - 4)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(color))
            painter.drawRoundedRect(QRectF(x - 5, self.height() / 2 - 12, 10, 24), 4, 4)
        if self._playhead is not None:
            painter.setPen(QPen(QColor("#ffffff"), 1))
            x = GRAB / 2 + self._playhead * (self.width() - GRAB)
            painter.drawLine(int(x), 4, int(x), self.height() - 4)
