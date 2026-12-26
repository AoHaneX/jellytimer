"""Error dialog shared with OctoTap: a red badge, a title, the message and one OK button on the same framed picture.

``show_error`` is its only entry point. Every warning of ``widgets.inform`` goes through it.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ..paths import asset
from .theme import style_title
from .widgets import button, label

CORNER = (480, 300)  # a corner of the picture, in its own pixels


def paint_framed(widget: QWidget, image: QPixmap, corner: tuple[int, int]) -> None:
    """Draw a framed picture in nine parts: corners keep their shape, edges and middle stretch with the window."""
    if image.isNull():
        return
    painter = QPainter(widget)
    w, h, iw, ih = widget.width(), widget.height(), image.width(), image.height()
    scale = w / iw
    cw, ch = min(corner[0] * scale, w / 2), min(corner[1] * scale, h / 2)
    sw, sh = corner
    xs, ys = [0.0, cw, w - cw, float(w)], [0.0, ch, h - ch, float(h)]
    sx, sy = [0, sw, iw - sw, iw], [0, sh, ih - sh, ih]
    for row in range(3):
        for col in range(3):
            target = QRectF(xs[col], ys[row], xs[col + 1] - xs[col], ys[row + 1] - ys[row])
            source = QRectF(sx[col], sy[row], sx[col + 1] - sx[col], sy[row + 1] - sy[row])
            painter.drawPixmap(target, image, source)


BADGES = {  # kind -> (letter, background, border)
    "error": ("!", "#8a1830", "#ff6b86"),
    "info": ("i", "#0b5f86", "#1bc5eb"),
    "question": ("?", "#0b5f86", "#1bc5eb"),
}


class MessageDialog(QDialog):
    """Every message of the application: an error ("error"), a notice ("info") or a confirmation ("question").

    A confirmation has two buttons and ``exec()`` is Accepted only for the first; the second one has the focus.
    """

    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        message: str,
        kind: str = "error",
        yes: str = "OK",
        no: str = "",
        danger: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("JellyTimer")
        self.image = QPixmap(str(asset("backgrounds", "error.png")))
        letter, background, border = BADGES[kind]
        badge = QLabel(letter)
        badge.setFixedSize(40, 40)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet(
            f"background: {background}; color: #ffffff; border: 2px solid {border}; border-radius: 20px;"
            " font-size: 22px; font-weight: 700;"
        )
        heading = label(title, wrap=True)
        style_title(heading, 18)
        body = label(message, wrap=True)  # plain text: names and file names are user data
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        text = QVBoxLayout()
        text.setSpacing(6)
        text.addWidget(heading)
        text.addWidget(body)
        text.addStretch(1)
        top = QHBoxLayout()
        top.setSpacing(14)
        top.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
        top.addLayout(text, 1)
        self.yes = button(yes, "stop" if danger else "primary", self.accept)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        if no:
            self.no = button(no, "flat", self.reject)
            buttons.addWidget(self.no)
            self.no.setDefault(True)
        else:
            self.yes.setDefault(True)
        buttons.addWidget(self.yes)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 14)  # clear of the picture's frame
        layout.setSpacing(10)
        layout.addLayout(top)
        layout.addLayout(buttons)
        # A wrapped label reports a tall size hint: size the window from the text at its final width instead.
        width = 440 if len(message) > 90 or "\n" in message else 380
        self.setFixedWidth(width)
        self.setFixedHeight(max(layout.totalHeightForWidth(width), 150))
        self.setSizeGripEnabled(False)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        paint_framed(self, self.image, CORNER)


def show_error(parent: QWidget | None, title: str, message: str) -> None:
    show_message(parent, title, message, "error")


def show_message(parent: QWidget | None, title: str, message: str, kind: str = "info", **options: object) -> bool:
    """True when the first button was pressed."""
    # While a modal dialog is open Qt blocks every window outside its hierarchy: join it.
    dialog = MessageDialog(QApplication.activeModalWidget() or parent, title, message, kind, **options)  # type: ignore[arg-type]
    return bool(dialog.exec())
