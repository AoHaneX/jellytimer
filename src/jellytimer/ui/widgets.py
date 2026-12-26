"""Reusable widgets: panels, fixed-cell digits, the floating mascot, the sound editor, small helpers."""

from __future__ import annotations

import math
from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QBitmap, QColor, QFontMetricsF, QImage, QMovie, QPainter, QPen, QRegion
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractScrollArea,
    QAbstractSpinBox,
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QMenu,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QTableWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..models.sound import DEFAULT_SOUND, SILENT, SoundPlan
from ..paths import asset
from .icons import icon
from .theme import nav_icon, pixmap, title_font, tokens, tr


class WheelGuard(QObject):
    """Install on the application: spin boxes, combo boxes and sliders react to the wheel only after a mouse click.

    Otherwise the wheel scrolls the page and the pointer passing over a field would change its value by accident.
    A field that merely received the focus (first field of a page, Tab key) does not count: it must be clicked.
    """

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._clicked: QWidget | None = None

    @staticmethod
    def _field(widget: QWidget) -> QWidget | None:
        field: QWidget | None = widget
        while field is not None and not isinstance(field, QAbstractSpinBox | QComboBox | QSlider):
            field = None if field.isWindow() else field.parentWidget()  # an open combo list is a window: leave it alone
        return field

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if not isinstance(watched, QWidget):
            return False
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress:
            field = self._field(watched)
            if isinstance(field, QSpinBox | QDoubleSpinBox) and field is not self._clicked:
                QTimer.singleShot(0, field.selectAll)  # after the click placed the cursor: typing replaces the number
            self._clicked = field  # a click anywhere else makes the next field click necessary again
            return False
        if kind == QEvent.Type.FocusIn and event.reason() != Qt.FocusReason.MouseFocusReason:
            self._clicked = None  # focus by Tab or by the window opening is not a click
            return False
        if kind != QEvent.Type.Wheel:
            return False
        field = self._field(watched)
        if field is None or field is self._clicked:
            return False
        page = field.parentWidget()
        while page is not None and not isinstance(page, QAbstractScrollArea):
            page = page.parentWidget()
        if page is not None:
            QApplication.sendEvent(page.viewport(), event)  # the page scrolls instead (an ignored wheel is not relayed)
        return True


def label(text: str = "", muted: bool = False, role: str = "", wrap: bool | None = None) -> QLabel:
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)  # names are user data: never interpreted as HTML
    if muted:
        widget.setProperty("muted", True)
    if role:
        widget.setProperty("role", role)
    widget.setWordWrap(muted if wrap is None else wrap)  # muted text is explanatory: it wraps instead of widening
    widget.setMinimumWidth(1)  # 0 would fall back to the size hint: a long name is clipped, not a horizontal scroll bar
    return widget


def button(
    text: str,
    role: str = "",
    slot: Callable[..., object] | None = None,  # "..." : mypy cannot infer lambdas with default arguments otherwise
    tip: str = "",
    icon: str = "",
) -> QPushButton:
    """``icon`` names a shared pictogram (see ui/icons.py); with no text the button is a square icon button."""
    widget = QPushButton(text)
    if icon:
        set_icon(widget, icon, "danger" if role == "danger" else "default")
    if role:
        widget.setProperty("role", role)
    if slot:
        widget.clicked.connect(lambda _checked=False: slot())
    if tip:
        widget.setToolTip(tip)
        widget.setAccessibleName(tip)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    return widget


def tool_button(icon_name: str, tip: str, slot: Callable | None = None, checkable: bool = False) -> QToolButton:
    """Small icon-only button for title bars (PNG from the shared set, else the drawn pictogram)."""
    btn = QToolButton()
    btn.setIcon(nav_icon(icon_name))
    btn.setIconSize(QSize(20, 20))
    btn.setToolTip(tip)
    btn.setAccessibleName(tip)
    btn.setCheckable(checkable)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if slot is not None:
        btn.clicked.connect(slot)
    return btn


def set_icon(widget: QPushButton, name: str, tone: str = "default") -> None:
    widget.setIcon(icon(name, tone))
    widget.setIconSize(QSize(18, 18))


def show_child(widget: QWidget, shown: bool) -> None:
    """Show or hide a child widget. A widget that has no parent yet is never shown here: Qt would open a window of its
    own (a flash on screen, a few milliseconds each) before the layout adopts it. It appears with its parent."""
    if shown and widget.parent() is None:
        return
    widget.setVisible(shown)


def repolish(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)


MenuEntry = tuple[str, Callable[[], object], bool] | None  # (text, action, enabled); None is a separator


def build_menu(parent: QWidget, entries: list[MenuEntry]) -> QMenu:
    menu = QMenu(parent)
    for entry in entries:
        if entry is None:
            menu.addSeparator()
            continue
        text, slot, enabled = entry
        action = menu.addAction(text)
        action.setEnabled(enabled)
        action.triggered.connect(lambda _=False, f=slot: f())
    return menu


def attach_menu(widget: QWidget, entries: Callable[[], list[MenuEntry]]) -> None:
    """Right click on ``widget`` pops up ``entries()``, read at that moment so the choices follow the current state."""
    widget.context_entries = entries  # type: ignore[attr-defined]  # tests build the menu without opening it
    widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    widget.customContextMenuRequested.connect(lambda pos: build_menu(widget, entries()).exec(widget.mapToGlobal(pos)))


def ask(parent: QWidget, title: str, text: str, yes: str = "Oui", no: str = "Non", danger: bool = False) -> bool:
    """``danger`` paints the confirming button red, like the other stop buttons."""
    from .errors import show_message

    return show_message(parent, title, text, "question", yes=yes, no=no, danger=danger)


def inform(parent: QWidget | None, title: str, text: str, warning: bool = False) -> None:
    from .errors import show_message  # every message of the application shares the OctoTap error window look

    show_message(parent, title, text, "error" if warning else "info")


class Panel(QFrame):
    """Rounded translucent night-blue panel, optionally with a section title."""

    def __init__(self, title: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("panel")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(14, 12, 14, 12)
        self.body.setSpacing(8)
        if title:
            self.body.addWidget(label(title, role="section"))

    def add(self, widget: QWidget | QLayout) -> None:
        if isinstance(widget, QWidget):
            self.body.addWidget(widget)
        else:
            self.body.addLayout(widget)


class Switch(QAbstractButton):
    """Pill-shaped on/off switch, for things that are armed (an alarm); check boxes stay for options."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(46, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        on, w, h = self.isChecked(), self.width(), self.height()
        edge = tokens("border.focus") if on or self.hasFocus() else tokens("border.input")
        painter.setPen(QPen(QColor(edge), 1))
        painter.setBrush(QColor(tokens("progress.fill") if on else tokens("surface.input")))
        painter.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), h / 2, h / 2)
        knob = h - 8
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#ffffff" if on else tokens("text.secondary")))
        painter.drawEllipse(QRectF(w - 4 - knob if on else 4, 4, knob, knob))


class WrapCheck(QCheckBox):
    """A check box whose text wraps (QCheckBox cannot), so long options never widen a phone-sized window."""

    INDENT = 28

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._text = QLabel(text, self)
        self._text.setTextFormat(Qt.TextFormat.PlainText)
        self._text.setWordWrap(True)
        self._text.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._text.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)

    def setText(self, text: str) -> None:  # noqa: N802 - Qt API name
        self._text.setText(text)
        self.updateGeometry()

    def text(self) -> str:
        return self._text.text()

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return max(26, self._text.heightForWidth(max(40, width - self.INDENT)) + 4)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.INDENT + self._text.sizeHint().width(), self.heightForWidth(10_000))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.INDENT + 80, 26)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._text.setGeometry(self.INDENT, 0, max(0, self.width() - self.INDENT), self.height())


class FlowLayout(QLayout):
    """Left-to-right layout that wraps onto new lines, so button rows never force the window wider."""

    def __init__(self, spacing: int = 8) -> None:
        super().__init__()
        self._items: list[QLayoutItem] = []
        self._spacing = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item: QLayoutItem) -> None:  # noqa: N802 - Qt API name
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:  # noqa: N802
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> QLayoutItem | None:  # noqa: N802
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._place(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._place(rect, apply=True)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802
        size = QSize()
        for item in self._items:
            if not item.isEmpty():
                size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _place(self, rect: QRect, apply: bool) -> int:
        m = self.contentsMargins()
        area = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line_h = area.x(), area.y(), 0
        for item in self._items:
            if item.isEmpty():
                continue  # a hidden widget takes no room
            hint = item.sizeHint()
            if x > area.x() and x + hint.width() > area.right() + 1:
                x, y, line_h = area.x(), y + line_h + self._spacing, 0
            if apply:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._spacing
            line_h = max(line_h, hint.height())
        return y + line_h - rect.y() + m.bottom()


def flow(*items: QWidget, spacing: int = 8) -> FlowLayout:
    layout = FlowLayout(spacing)
    for item in items:
        layout.addWidget(item)
    return layout


def row(*items: QWidget | int | None, spacing: int = 8) -> QHBoxLayout:
    layout = QHBoxLayout()
    layout.setSpacing(spacing)
    layout.setContentsMargins(0, 0, 0, 0)
    for item in items:
        if item is None:
            layout.addStretch(1)
        elif isinstance(item, int):
            layout.addSpacing(item)
        else:
            layout.addWidget(item)
    return layout


class ResponsiveTable(QTableWidget):
    """Table that hides its secondary columns when the window is phone-sized."""

    def __init__(self, rows: int, columns: int, secondary: tuple[int, ...], threshold: int = 480) -> None:
        super().__init__(rows, columns)
        self._secondary, self._threshold = secondary, threshold

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        narrow = self.viewport().width() < self._threshold
        for column in self._secondary:
            if self.isColumnHidden(column) != narrow:
                self.setColumnHidden(column, narrow)


class DigitLabel(QWidget):
    """Large time display where every digit has the same cell width, so the text never jitters while counting."""

    def __init__(self, text: str = "00:00", size: int = 72, fit: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._text, self._size, self._fit = text, size, fit
        self._color = QColor(tokens("text.primary"))
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.setAccessibleName(tr("Temps"))

    def set_text(self, text: str) -> None:
        if text != self._text:
            old_cells = len(self._text)
            self._text = text
            if len(text) != old_cells:
                self.updateGeometry()
            self.update()

    def set_color(self, color: str) -> None:
        self._color = QColor(color)
        self.update()

    def _cells(self, size: float) -> tuple[list[tuple[str, float]], float, QFontMetricsF]:
        font = title_font(max(8, int(size)))
        fm = QFontMetricsF(font)
        digit = max(fm.horizontalAdvance(str(d)) for d in range(10))
        cells = [(c, digit if c.isdigit() else fm.horizontalAdvance(c)) for c in self._text]
        return cells, sum(w for _, w in cells), fm

    def sizeHint(self) -> QSize:
        _, width, fm = self._cells(self._size)
        return QSize(int(width) + 4, int(fm.height()) + 4)

    def minimumSizeHint(self) -> QSize:
        return QSize(60, 24)  # the digits shrink to fit, so a phone-sized window never clips them

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        hint = self.sizeHint()
        return min(hint.height(), max(24, int(width * hint.height() / hint.width())))

    def paintEvent(self, _event) -> None:  # noqa: N802
        size = float(self._size)
        cells, width, fm = self._cells(size)
        if width > 0:
            factor = min(self.width() / (width + 4), self.height() / (fm.height() + 2))
            size = max(10.0, size * (factor if self._fit else min(1.0, factor)))
            cells, width, fm = self._cells(size)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setFont(title_font(max(8, int(size))))
        painter.setPen(self._color)
        x = (self.width() - width) / 2
        y = (self.height() - fm.height()) / 2
        for char, cell in cells:
            painter.drawText(QRectF(x, y, cell, fm.height()), Qt.AlignmentFlag.AlignCenter, char)
            x += cell


def mascot_gif():
    """The mascot animation (first `assets/branding/*.gif`), or None when the artwork has not been added."""
    return next(iter(sorted(asset("branding").glob("*.gif"))), None)


def _opaque_box(image: QImage) -> QRect:
    """Bounding box of the visible (non-transparent) pixels."""
    return QRegion(QBitmap.fromImage(image.createAlphaMask())).boundingRect()


class MascotLabel(QLabel):
    """The official mascot; floats gently when animations are on. Clicking it plays the GIF once, if there is one."""

    spun = Signal()  # the clock starts turning

    def __init__(self, resource: str, size: int, animated: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._offset = 0.0
        self._size = size
        picture = pixmap("branding", resource)
        self._picture = picture.scaled(
            size * 2, size * 2, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
        self._picture.setDevicePixelRatio(2)
        self.setFixedSize(size, size + 12)
        self.setAccessibleName("Mascotte JellyTimer")
        self._anim = QVariantAnimation(self)  # one full up-and-down cycle, looped: no jump when it starts over
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(2600)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._moved)
        self._movie: QMovie | None = None
        gif = mascot_gif()
        if gif:
            self._movie = QMovie(str(gif), parent=self)
            self._movie.jumpToFrame(0)
            # The GIF has wider margins than the still: its visible part is mapped onto the still's, same size and place.
            self._gif_box = _opaque_box(self._movie.currentImage())
            self._still_box = _opaque_box(self._picture.toImage())
            self._movie.frameChanged.connect(self._frame)
            self._movie.stateChanged.connect(lambda _state: self.update())
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.set_animated(animated)

    def playing_gif(self) -> bool:
        return self._movie is not None and self._movie.state() == QMovie.MovieState.Running

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self._movie and not self.playing_gif() and event.button() == Qt.MouseButton.LeftButton:
            self._movie.jumpToFrame(0)
            self._movie.start()
            self.spun.emit()
        super().mousePressEvent(event)

    def _frame(self, number: int) -> None:
        movie = self._movie
        if movie and number >= movie.frameCount() - 1:  # one pass only, even when the GIF loops forever
            QTimer.singleShot(max(1, movie.nextFrameDelay()), movie.stop)
        self.update()

    def set_animated(self, on: bool) -> None:
        if on:
            self._anim.start()
        else:
            self._anim.stop()
            self._offset = 0.0
            self.update()

    def _moved(self, value: float) -> None:
        self._offset = -5.0 * math.cos(2 * math.pi * float(value))  # starts at the top, goes down, comes back up
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        if self.playing_gif() and self._movie:
            box = self._still_box
            frame = (
                self._movie.currentImage()
                .copy(self._gif_box)
                .scaled(box.size(), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            )
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(
                QRectF(box.x() / 2, 6 + self._offset + box.y() / 2, box.width() / 2, box.height() / 2), frame
            )
            return
        painter.drawPixmap(0, int(6 + self._offset), self._picture)


class SoundPlanEditor(QWidget):
    """Choose a sound and how it rings: volume, loop, maximum duration, fade-in. Includes a preview button."""

    def __init__(self, service, plan: SoundPlan | None = None, loop: bool = True, duration: bool = True,
                 fade: bool = False, parent: QWidget | None = None) -> None:  # fmt: skip
        super().__init__(parent)
        self.service = service
        self._key = f"editor-{id(self)}"
        self.combo = QComboBox()
        self.preview = button("", tip=tr("Préécouter"), icon="play")
        self.preview.setFixedWidth(42)
        self.preview.clicked.connect(self._toggle_preview)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume_label = label("80 %")
        self.volume.valueChanged.connect(lambda v: self.volume_label.setText(f"{v} %"))
        self.loop = WrapCheck(tr("En boucle"))
        show_child(self.loop, loop)
        self.max_seconds = QSpinBox()
        self.max_seconds.setRange(1, 3600)
        self.max_seconds.setSuffix(" s")
        self.duration_caption = label(tr("Durée max."), muted=True)
        show_child(self.max_seconds, duration)
        show_child(self.duration_caption, duration)
        self.fade = QSpinBox()
        self.fade.setRange(0, 600)
        self.fade.setSuffix(" s")
        self.fade_caption = label(tr("Montée du volume"), muted=True)
        show_child(self.fade, fade)
        show_child(self.fade_caption, fade)
        self.note = label("", muted=True, wrap=True)
        self.note.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addLayout(row(self.combo, self.preview))
        layout.addLayout(row(label(tr("Volume"), muted=True), self.volume, self.volume_label))
        layout.addWidget(self.loop)
        layout.addLayout(row(self.duration_caption, None, self.max_seconds))
        layout.addLayout(row(self.fade_caption, None, self.fade))
        layout.addWidget(self.note)
        self.combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.reload_sounds()
        self.set_plan(plan or SoundPlan())
        self.combo.currentIndexChanged.connect(lambda _index: self.stop_preview())  # the old sound must not play on

    def reload_sounds(self) -> None:
        current = self.combo.currentData()
        self.combo.clear()
        self.combo.addItem(tr("Son par défaut"), DEFAULT_SOUND)
        self.combo.addItem(tr("Silencieux"), SILENT)
        for sound in self.service.library.all():
            self.combo.addItem(f"{sound.name}", sound.id)
        if current is not None:
            self._select(current)

    def _select(self, sound_id: str) -> None:
        index = self.combo.findData(sound_id)
        if index < 0:
            self.combo.addItem(tr("Son introuvable (remplacé par le son par défaut)"), sound_id)
            index = self.combo.count() - 1
        self.combo.setCurrentIndex(index)

    def set_plan(self, plan: SoundPlan) -> None:
        self._select(plan.sound_id)
        self.volume.setValue(plan.volume)
        self.loop.setChecked(plan.loop)
        self.max_seconds.setValue(plan.max_seconds)
        self.fade.setValue(plan.fade_in_s)

    def plan(self) -> SoundPlan:
        return SoundPlan(
            self.combo.currentData(),
            self.volume.value(),
            self.loop.isChecked(),
            self.max_seconds.value(),
            self.fade.value(),
        )

    def _toggle_preview(self) -> None:
        if self.service.audio.is_playing(self._key):
            self.stop_preview()
            return
        plan = self.plan()
        plan.loop, plan.max_seconds, plan.fade_in_s = False, 6, 0
        result = self.service.audio.play(self._key, plan)
        self.note.setVisible(bool(result.message))
        self.note.setText(result.message)
        set_icon(self.preview, "stop" if self.service.audio.is_playing(self._key) else "play")

    def stop_preview(self) -> None:
        self.service.audio.stop(self._key)
        set_icon(self.preview, "play")

    def hideEvent(self, event) -> None:  # noqa: N802
        self.stop_preview()
        super().hideEvent(event)


class SmallProgress(QProgressBar):
    def __init__(self) -> None:
        super().__init__()
        self.setRange(0, 1000)
        self.setTextVisible(False)

    def set_fraction(self, value: float) -> None:
        self.setValue(int(max(0.0, min(1.0, value)) * 1000))


class DurationEdit(QWidget):
    """Hours, minutes and seconds."""

    def __init__(self, seconds: int = 300, max_hours: int = 23, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.h, self.m, self.s = QSpinBox(), QSpinBox(), QSpinBox()
        for spin, high, suffix in ((self.h, max_hours, " h"), (self.m, 59, " min"), (self.s, 59, " s")):
            spin.setRange(0, high)
            spin.setSuffix(suffix)
            spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        layout = row(self.h, self.m, self.s)
        self.setLayout(layout)
        self.set_seconds(seconds)

    def seconds(self) -> int:
        return self.h.value() * 3600 + self.m.value() * 60 + self.s.value()

    def set_seconds(self, seconds: int) -> None:
        self.h.setValue(seconds // 3600)
        self.m.setValue(seconds % 3600 // 60)
        self.s.setValue(seconds % 60)
