"""Pictograms shared with the other ReefKit apps (Narwhave, SquidLink): same 64 px geometry, round caps, ReefKit icon cyan.

The charter's metallic PNG icons (home, history, settings, check) and the navigation icons are bitmaps in
``assets/icons``; a PNG named after an icon always wins over the drawing, so a bitmap dropped in that folder is picked
up without code.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from functools import cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

from ..paths import asset
from .theme import ICON_CYAN, tokens

GRID = 64
STROKE = 5.0
_SIZES = (16, 24, 32, 48, 64)


def _poly(*points: tuple[float, float]) -> QPolygonF:
    return QPolygonF([QPointF(x, y) for x, y in points])


def _play(p: QPainter) -> None:
    p.setBrush(p.pen().color())
    p.drawPolygon(_poly((20, 12), (52, 32), (20, 52)))


def _pause(p: QPainter) -> None:
    p.setBrush(p.pen().color())
    p.drawRoundedRect(QRectF(16, 12, 11, 40), 2, 2)
    p.drawRoundedRect(QRectF(37, 12, 11, 40), 2, 2)


def _stop(p: QPainter) -> None:
    p.setBrush(p.pen().color())
    p.drawRoundedRect(QRectF(15, 15, 34, 34), 4, 4)


def _tray(p: QPainter) -> None:
    p.drawPolyline(_poly((10, 40), (10, 54), (54, 54), (54, 40)))


def _import(p: QPainter) -> None:
    _tray(p)
    p.drawLine(QPointF(32, 8), QPointF(32, 40))
    p.drawPolyline(_poly((20, 29), (32, 41), (44, 29)))


def _undo(p: QPainter, mirror: bool = False) -> None:
    if mirror:
        p.translate(GRID, 0)
        p.scale(-1, 1)
    path = QPainterPath(QPointF(16, 26))
    path.lineTo(40, 26)
    path.cubicTo(QPointF(58, 26), QPointF(58, 52), QPointF(40, 52))
    path.lineTo(26, 52)
    p.drawPath(path)
    p.drawPolyline(_poly((26, 14), (14, 26), (26, 38)))


def _delete(p: QPainter) -> None:
    p.drawLine(QPointF(12, 18), QPointF(52, 18))
    p.drawPolyline(_poly((25, 18), (25, 11), (39, 11), (39, 18)))
    p.drawPolyline(_poly((17, 18), (20, 55), (44, 55), (47, 18)))
    p.drawLine(QPointF(28, 28), QPointF(28, 45))
    p.drawLine(QPointF(36, 28), QPointF(36, 45))


def _plus(p: QPainter) -> None:
    p.drawLine(QPointF(32, 12), QPointF(32, 52))
    p.drawLine(QPointF(12, 32), QPointF(52, 32))


def _edit(p: QPainter) -> None:
    p.drawPolygon(_poly((14, 50), (16, 40), (44, 12), (52, 20), (24, 48)))
    p.drawLine(QPointF(38, 18), QPointF(46, 26))


def _copy(p: QPainter) -> None:
    """Two overlapping sheets: the front one full, the back one only where it shows."""
    p.drawRoundedRect(QRectF(22, 22, 32, 34), 4, 4)
    p.drawPolyline(_poly((16, 44), (10, 44), (10, 8), (42, 8), (42, 16)))


def _external(p: QPainter) -> None:
    """ "Open in a new window": a square with an arrow leaving through its top right corner."""
    p.drawPolyline(_poly((28, 12), (10, 12), (10, 54), (52, 54), (52, 36)))
    p.drawLine(QPointF(30, 34), QPointF(54, 10))
    p.drawPolyline(_poly((38, 10), (54, 10), (54, 26)))


def _calendar(p: QPainter) -> None:
    p.drawRoundedRect(QRectF(8, 12, 48, 44), 5, 5)
    p.drawLine(QPointF(8, 25), QPointF(56, 25))
    p.drawLine(QPointF(20, 6), QPointF(20, 17))
    p.drawLine(QPointF(44, 6), QPointF(44, 17))
    for x, y in ((20, 36), (32, 36), (44, 36), (20, 46), (32, 46)):
        p.drawPoint(QPointF(x, y))


def _save(p: QPainter) -> None:
    """Floppy disk: "keep this as a program"."""
    p.drawPolygon(_poly((10, 10), (44, 10), (54, 20), (54, 54), (10, 54)))
    p.drawRect(QRectF(20, 10, 20, 14))
    p.drawRect(QRectF(18, 36, 28, 18))


def _chevron(p: QPainter, up: bool = True) -> None:
    """Move up / move down: a plain chevron, drawn like the other pictograms instead of a text glyph."""
    top, bottom = (24, 42) if up else (42, 24)
    p.drawPolyline(_poly((16, bottom), (32, top), (48, bottom)))


def _star(p: QPainter, filled: bool = False) -> None:
    """Favourite: outline when it is not, filled (gold tone) when it is."""
    points = []
    for i in range(10):
        radius = 26 if i % 2 == 0 else 11
        angle = math.pi / 5 * i - math.pi / 2
        points.append((32 + radius * math.cos(angle), 34 + radius * math.sin(angle)))
    if filled:
        p.setBrush(p.pen().color())
    p.drawPolygon(_poly(*points))


def _wrench(p: QPainter) -> None:
    """Open-end spanner lying along the diagonal: "settings of this one"."""
    p.translate(32, 32)
    p.rotate(-45)
    p.drawPolygon(
        _poly(
            (-26, -4),
            (2, -4),
            (6, -12),
            (26, -12),
            (26, -5),
            (15, -5),
            (15, 5),
            (26, 5),
            (26, 12),
            (6, 12),
            (2, 4),
            (-26, 4),
        )
    )


DRAWINGS: dict[str, Callable[[QPainter], None]] = {
    "play": _play,
    "pause": _pause,
    "stop": _stop,
    "import": _import,
    "undo": _undo,
    "delete": _delete,
    "add": _plus,
    "edit": _edit,
    "copy": _copy,
    "external": _external,
    "save": _save,
    "calendar": _calendar,
    "up": _chevron,
    "down": lambda p: _chevron(p, up=False),
    "star": _star,
    "star_on": lambda p: _star(p, filled=True),
    "wrench": _wrench,
}


def render(name: str, size: int, color: QColor) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size / GRID, size / GRID)
    pen = QPen(color, STROKE, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    DRAWINGS[name](painter)
    painter.end()
    return pixmap


TONES = {"default": ICON_CYAN, "danger": "#ff6b81", "gold": "#f3c24a"}


@cache
def icon(name: str, tone: str = "default") -> QIcon:
    """Icon with a normal (cyan, or danger red) and a disabled (muted) state. Needs a QGuiApplication."""
    custom = asset("icons", f"{name}.png")
    if custom.is_file():
        return QIcon(str(custom))
    if name not in DRAWINGS:
        raise KeyError(f"Unknown icon: {name}")
    result = QIcon()
    normal, disabled = QColor(TONES[tone]), QColor(tokens("text.disabled"))
    for size in _SIZES:
        result.addPixmap(render(name, size, normal), QIcon.Mode.Normal)
        result.addPixmap(render(name, size, disabled), QIcon.Mode.Disabled)
    return result
