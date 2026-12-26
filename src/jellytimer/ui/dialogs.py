"""Editing dialogs (alarm, program) and the ring window."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

from PySide6.QtCore import QDate, Qt, QTime
from PySide6.QtGui import QColor, QGuiApplication, QTextCharFormat
from PySide6.QtWidgets import (
    QCalendarWidget,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTextEdit,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from ..core.formatting import format_duration, format_when
from ..models.alarm import WEEKDAYS, Alarm
from ..models.common import ValidationError
from ..models.program import CATEGORIES, ICONS, KIND_LABELS, Phase, Program, nap_from_params, pomodoro_from_params
from ..models.sound import DEFAULT_SOUND, SILENT, SoundPlan
from ..paths import asset
from ..services.audio import ResolvedSound
from ..services.events import RingInfo
from .theme import app_icon, paint_backdrop, style_title, tokens, tr
from .widgets import (
    DurationEdit,
    FlowLayout,
    MascotLabel,
    SoundPlanEditor,
    WrapCheck,
    button,
    flow,
    inform,
    label,
    row,
    show_child,
)

ALARM_MODES = [
    ("next", "Une fois (prochaine occurrence)"),
    ("dates", "Date(s) précise(s)"),
    ("days", "Jours de la semaine"),
]


def _form(parent: QWidget | None = None) -> QFormLayout:
    """Label above its field: a narrow dialog never needs a horizontal scroll bar."""
    form = QFormLayout(parent) if parent is not None else QFormLayout()
    form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
    return form


def _scrolling(dialog: QDialog, *items: QWidget | QLayout) -> QVBoxLayout:
    """Put ``items`` in a vertical scroll area above the dialog's fixed button row; returns the dialog layout."""
    content = QWidget()
    inner = QVBoxLayout(content)
    inner.setContentsMargins(0, 0, 8, 0)
    for item in items:
        inner.addLayout(item) if isinstance(item, QLayout) else inner.addWidget(item)
    inner.addStretch(1)
    layout = QVBoxLayout(dialog)
    layout.addWidget(_scroll_area(content), 1)
    return layout


def _scroll_area(content: QWidget) -> QScrollArea:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setWidget(content)
    return scroll


def _buttons(dialog: QDialog, ok_text: str = "Enregistrer") -> QDialogButtonBox:
    box = QDialogButtonBox()
    ok = box.addButton(tr(ok_text), QDialogButtonBox.ButtonRole.AcceptRole)
    ok.setProperty("role", "action")
    box.addButton(tr("Annuler"), QDialogButtonBox.ButtonRole.RejectRole)
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    return box


class DatesPicker(QDialog):
    """Month calendar where each click selects or unselects a day; OK keeps every selected day at once."""

    def __init__(self, selected: list[QDate], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Choisir des dates"))
        self.chosen: set[QDate] = set(selected)
        self.calendar = QCalendarWidget()
        self.calendar.setGridVisible(False)
        self.calendar.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        self.calendar.setMinimumDate(QDate.currentDate())
        self.calendar.clicked.connect(self._toggle)
        self.count = label("", muted=True)
        layout = QVBoxLayout(self)
        layout.addWidget(label(tr("Cliquez sur les jours à ajouter ; un second clic retire le jour."), muted=True))
        layout.addWidget(self.calendar)
        layout.addWidget(self.count)
        layout.addWidget(_buttons(self, "OK"))
        self._paint()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        paint_backdrop(self, "choix-dates.webp")

    def _toggle(self, day: QDate) -> None:
        self.chosen ^= {day}
        self._paint()

    def _paint(self) -> None:
        self.calendar.setDateTextFormat(QDate(), QTextCharFormat())  # forget every previous mark
        mark = QTextCharFormat()
        mark.setBackground(QColor(tokens("text.accent")))
        mark.setForeground(QColor(tokens("surface.window")))
        mark.setFontWeight(700)
        for day in self.chosen:
            self.calendar.setDateTextFormat(day, mark)
        self.count.setText(tr("{n} date(s) choisie(s)").format(n=len(self.chosen)))

    def dates(self) -> list[QDate]:
        return sorted(self.chosen)


def place_beside(dialog: QDialog, window: QWidget | None) -> None:
    """Open a narrow dialog against the right edge of the main window when the screen has room for it."""
    if window is None:
        return
    frame = window.frameGeometry()
    screen = (window.screen() or QGuiApplication.primaryScreen()).availableGeometry()
    x = frame.right() + 8
    if x + dialog.width() > screen.right():
        x = max(screen.left(), frame.left() - dialog.width() - 8)  # no room on the right: on its left
    dialog.move(x, max(screen.top(), min(frame.top(), screen.bottom() - dialog.height())))


class PlacedDialog(QDialog):
    """A dialog that opens beside its parent window the first time it is shown."""

    _placed = False

    def showEvent(self, event) -> None:  # noqa: N802
        if not self._placed:
            self._placed = True
            place_beside(self, self.parentWidget().window() if self.parentWidget() else None)
        super().showEvent(event)


class AlarmDialog(PlacedDialog):
    """Narrow and tall like the app itself: every field under the previous one, only what the repeat mode needs."""

    def __init__(self, service, alarm: Alarm | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.service = service
        self.base = alarm or Alarm(name=tr("Alarme"), time="08:00")
        self.setWindowTitle(tr("Modifier l'alarme") if alarm else tr("Nouvelle alarme"))
        self.setMinimumSize(360, 480)
        self.resize(400, 720)
        self.name = QLineEdit(self.base.name)
        self.name.setMaxLength(120)
        self.time = QTimeEdit(QTime.fromString(self.base.time, "HH:mm"))
        self.time.setDisplayFormat("HH:mm")
        self.mode = QComboBox()
        for key, text in ALARM_MODES:
            self.mode.addItem(tr(text), key)
        # several dates: pick one with the arrows (or type it) and press "+", or tick many in the calendar
        self.date = QDateEdit(QDate.currentDate())
        self.date.setMinimumDate(QDate.currentDate())
        self.date.setDisplayFormat("dd/MM/yyyy")
        self.dates: set[QDate] = set()
        self.dates_list = QVBoxLayout()
        self.dates_list.setSpacing(4)
        self.days = [WrapCheck(tr(name)) for name in WEEKDAYS]
        self.description = QTextEdit(self.base.description)
        self.description.setFixedHeight(60)
        self.sound = SoundPlanEditor(service, self.base.sound, loop=True, duration=False)
        self.ring = QSpinBox()
        self.ring.setRange(5, 3600)
        self.ring.setSuffix(" s")
        self.ring.setValue(self.base.ring_seconds)
        self.snooze = QSpinBox()
        self.snooze.setRange(1, 180)
        self.snooze.setSuffix(" min")
        self.snooze.setValue(self.base.snooze_minutes)
        self.enabled = WrapCheck(tr("Alarme activée"))
        self.enabled.setChecked(self.base.enabled)
        self.next_label = label("", role="accent", wrap=True)

        self.dates_box = QWidget()
        box = QVBoxLayout(self.dates_box)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)
        add = button("", slot=self._add_date, tip=tr("Ajouter cette date à la liste"), icon="add")
        calendar = button("", slot=self._pick_dates, tip=tr("Ouvrir le calendrier"), icon="calendar")
        for b in (add, calendar):
            b.setFixedWidth(44)
        box.addLayout(row(self.date, add, calendar))
        box.addLayout(self.dates_list)
        self.days_box = QWidget()
        days = flow(*self.days)
        self.days_box.setLayout(days)

        content = QWidget()
        form = QVBoxLayout(content)
        form.setContentsMargins(0, 0, 8, 0)
        form.setSpacing(6)
        for caption, widget in (
            (tr("Nom"), self.name),
            (tr("Heure"), self.time),
            (tr("Répétition"), self.mode),
            (tr("Date"), self.dates_box),
            (tr("Jours"), self.days_box),
            (tr("Description"), self.description),
            (tr("Son"), self.sound),
            (tr("Durée de sonnerie"), self.ring),
            (tr("Report (snooze)"), self.snooze),
        ):
            heading = label(caption, muted=True)
            form.addWidget(heading)
            form.addWidget(widget)
            if widget is self.dates_box:
                self._dates_heading = heading
            elif widget is self.days_box:
                self._days_heading = heading
        form.addWidget(self.enabled)
        form.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addWidget(_scroll_area(content), 1)
        layout.addWidget(self.next_label)
        layout.addWidget(_buttons(self))
        self._init_mode()
        for signal in (self.time.timeChanged, self.mode.currentIndexChanged):
            signal.connect(self._refresh)
        for check in self.days:
            check.toggled.connect(self._refresh)
        self.mode.currentIndexChanged.connect(self._show_mode_fields)
        self._show_mode_fields()
        self._refresh()

    # --- dates ----------------------------------------------------------------------------------------------
    def _add_date(self) -> None:
        self.dates.add(self.date.date())
        self._render_dates()

    def _pick_dates(self) -> None:
        picker = DatesPicker(sorted(self.dates), self)
        if picker.exec():
            self.dates = set(picker.dates())
            self._render_dates()

    def _remove_date(self, day: QDate) -> None:
        self.dates.discard(day)
        self._render_dates()

    def _render_dates(self) -> None:
        while self.dates_list.count():
            item = self.dates_list.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                while item.layout().count():
                    inner = item.layout().takeAt(0)
                    if inner.widget():
                        inner.widget().deleteLater()
        for day in sorted(self.dates):
            remove = button(
                "", "danger", lambda d=day: self._remove_date(d), tip=tr("Retirer cette date"), icon="delete"
            )
            remove.setFixedWidth(40)
            self.dates_list.addLayout(
                row(label(f"{tr(WEEKDAYS[day.dayOfWeek() - 1])} {day.toString('dd/MM/yyyy')}"), None, remove)
            )
        self._refresh()

    # --- mode -----------------------------------------------------------------------------------------------
    def _init_mode(self) -> None:
        a = self.base
        if a.repeat == "dates" or (a.repeat == "once" and a.date and not a.is_next_occurrence):
            key = "dates"
            self.dates = {QDate.fromString(d, "yyyy-MM-dd") for d in (a.dates if a.repeat == "dates" else [a.date])}
        else:
            key = "next" if a.repeat == "once" else "days"  # daily, workdays and weekend are just ticked days
        self.mode.setCurrentIndex(self.mode.findData(key))
        ticked = {"daily": range(7), "workdays": range(5), "weekend": (5, 6)}.get(a.repeat, a.days)
        for index, check in enumerate(self.days):
            check.setChecked(index in ticked)
        self._render_dates()

    def _show_mode_fields(self) -> None:
        mode = self.mode.currentData()
        for widget in (self.dates_box, self._dates_heading):
            widget.setVisible(mode == "dates")
        for widget in (self.days_box, self._days_heading):
            widget.setVisible(mode == "days")

    def alarm(self) -> Alarm:
        mode = self.mode.currentData()
        repeat = {"next": "once", "dates": "dates", "days": "days"}[mode]
        return replace(
            self.base,
            name=self.name.text().strip() or tr("Alarme"),
            time=self.time.time().toString("HH:mm"),
            date=None,
            dates=[d.toString("yyyy-MM-dd") for d in sorted(self.dates)] if mode == "dates" else [],
            description=self.description.toPlainText().strip(),
            sound=self.sound.plan(),
            ring_seconds=self.ring.value(),
            enabled=self.enabled.isChecked(),
            repeat=repeat,
            days=[i for i, check in enumerate(self.days) if check.isChecked()],
            snooze_minutes=self.snooze.value(),
        )

    def _refresh(self) -> None:
        try:
            preview = Alarm.from_dict(replace(self.alarm(), armed_at=None, last_fired=None).to_dict())
        except ValidationError as exc:
            text = str(exc)
            self.next_label.setText(
                tr("Choisissez au moins un jour.")
                if "days" in text
                else tr("Ajoutez au moins une date.")
                if "dates" in text
                else text
            )
            return
        self.service.scheduler.arm(preview)
        when = self.service.scheduler.next_ring(preview)
        self.next_label.setText(
            tr("Prochaine sonnerie : ") + format_when(when, datetime.now())
            if when
            else tr("Cette alarme ne sonnera plus.")
        )

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        paint_backdrop(self, "minuteur.webp")

    def accept(self) -> None:
        if self.mode.currentData() == "dates" and not self.dates:
            self._add_date()  # the date typed in the field counts even if "+" was not pressed
        try:
            alarm = self.alarm()
            Alarm.from_dict(alarm.to_dict())
            if alarm.enabled and not self.service.can_ring(alarm):
                inform(
                    self,
                    tr("Alarme sans date à venir"),
                    tr("Toutes les dates sont passées : ajoutez une date à venir, ou décochez « Alarme activée »."),
                    warning=True,
                )
                return
            self.service.save_alarm(alarm)
        except ValidationError as exc:
            inform(self, tr("Alarme invalide"), str(exc), warning=True)
            return
        self.sound.stop_preview()
        super().accept()


class ProgramDialog(PlacedDialog):
    """Create or edit a program. ``kind`` pins the type (Pomodoro profile, nap) and hides the type selector."""

    def __init__(self, service, program: Program | None = None, kind: str | None = None,
                 parent: QWidget | None = None) -> None:  # fmt: skip
        super().__init__(parent)
        self.service = service
        self.editing = program is not None
        self.base = program or Program(name=tr("Nouveau programme"), kind=kind or "timer", category="Autres")
        self.setWindowTitle(tr("Modifier le programme") if program else tr("Nouveau programme"))
        self.setMinimumSize(360, 480)
        self.resize(420, 720)
        self.color = self.base.color
        self.name = QLineEdit(self.base.name)
        self.name.setMaxLength(120)
        self.category = QComboBox()
        self.category.setEditable(True)
        self.category.addItems([tr(c) for c in CATEGORIES])
        self.category.setCurrentText(tr(self.base.category))
        self.description = QLineEdit(self.base.description)
        self.icon = self.base.icon  # a key of ICONS, or any character or emoji typed by the user
        self.favorite = WrapCheck(tr("Favori (accès direct depuis l'accueil et la zone de notification)"))
        self.favorite.setChecked(self.base.favorite)
        self.kind = QComboBox()
        for key, text in KIND_LABELS.items():
            self.kind.addItem(tr(text), key)
        self.kind.setCurrentIndex(self.kind.findData(self.base.kind))
        self.kind.setEnabled(not self.editing and kind is None)
        self.stack = QStackedWidget()
        self._pages: dict[str, QWidget] = {}  # built the first time their kind is shown: most edits need only one
        self.kind.currentIndexChanged.connect(self._show_kind)
        self.kind.currentIndexChanged.connect(self.update)  # the picture behind differs for the Pomodoro type
        self._show_kind()
        swatches = self._build_swatches()
        self._paint_color()
        pictograms = self._build_icons()

        form = _form()
        form.setSpacing(10)
        form.addRow(tr("Nom"), self.name)
        if kind is None or self.editing:
            form.addRow(tr("Type"), self.kind)
        form.addRow(tr("Catégorie"), self.category)
        form.addRow(tr("Description"), self.description)
        form.addRow(tr("Couleur"), swatches)
        form.addRow(tr("Icône"), pictograms)
        layout = _scrolling(self, form, self.stack, self.favorite)
        layout.addWidget(_buttons(self))

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        paint_backdrop(self, "pomodoro.webp" if self.kind.currentData() == "pomodoro" else "minuteur.webp")

    def _show_kind(self) -> None:
        kind = self.kind.currentData()
        if kind not in self._pages:
            builder = {
                "timer": self._build_timer,
                "sequence": self._build_sequence,
                "pomodoro": self._build_pomodoro,
                "nap": self._build_nap,
            }[kind]
            builder()
            self._pages[kind] = self.stack.widget(self.stack.count() - 1)
        self.stack.setCurrentWidget(self._pages[kind])
        for key, page in self._pages.items():  # a page that is not shown must not widen the dialog
            policy = QSizePolicy.Policy.Preferred if key == kind else QSizePolicy.Policy.Ignored
            page.setSizePolicy(policy, policy)
        wanted = 540 if kind == "sequence" else 420  # a phase table needs more room than a few fields
        if self.width() != wanted:
            self.resize(wanted, self.height())

    # --- colour ---------------------------------------------------------------------------------------------
    SWATCHES = ("#1bc5eb", "#5fe3a1", "#f3a63f", "#ff6b81", "#a78bfa", "#f472b6", "#60a5fa", "#fbbf24", "#94a3b8")

    def _build_swatches(self) -> FlowLayout:
        layout = flow(spacing=8)
        self.swatches: dict[str, QPushButton] = {}
        for color in self.SWATCHES:
            swatch = self._swatch(lambda c=color: self._set_color(c), color)
            self.swatches[color] = swatch
            layout.addWidget(swatch)
        self.own_swatch = self._swatch(lambda: None, "")  # shows a colour that is not in the row: custom or older
        layout.addWidget(self.own_swatch)
        other = QPushButton("+")
        other.setFixedSize(30, 30)
        other.setCursor(Qt.CursorShape.PointingHandCursor)
        other.setToolTip(tr("Autre couleur…"))
        other.setStyleSheet(
            "QPushButton { background: transparent; color: #e6eef8; border: 1px dashed #5d88a8; border-radius: 15px;"
            " padding: 0; font-size: 18px; }"
        )
        other.clicked.connect(self._custom_color)
        layout.addWidget(other)
        return layout

    @staticmethod
    def _swatch(slot, tip: str) -> QPushButton:
        swatch = QPushButton()
        swatch.setFixedSize(30, 30)
        swatch.setCursor(Qt.CursorShape.PointingHandCursor)
        swatch.setToolTip(tip)
        swatch.clicked.connect(lambda _=False: slot())
        return swatch

    def _custom_color(self) -> None:
        chosen = QColorDialog.getColor(QColor(self.color), self, tr("Couleur du programme"))
        if chosen.isValid():
            self._set_color(chosen.name().lower())

    def _set_color(self, color: str) -> None:
        self.color = color
        self._paint_color()

    def _paint_color(self) -> None:
        def paint(swatch: QPushButton, color: str) -> None:
            border = "3px solid #ffffff" if color == self.color.lower() else "1px solid #164969"
            swatch.setStyleSheet(
                f"QPushButton {{ background: {color}; border: {border}; border-radius: 15px; padding: 0; }}"
            )

        for color, swatch in self.swatches.items():
            paint(swatch, color)
        own = self.color.lower() not in self.swatches
        self.own_swatch.setVisible(own)
        if own:
            self.own_swatch.setToolTip(self.color)
            paint(self.own_swatch, self.color.lower())

    # --- icon -----------------------------------------------------------------------------------------------
    def _build_icons(self) -> QVBoxLayout:
        """The pictograms as buttons, like the colours, and a field for any other character or emoji."""
        grid = flow(spacing=8)
        self.icon_buttons: dict[str, QPushButton] = {}
        for key, char in ICONS.items():
            pick = QPushButton(char)
            pick.setFixedSize(30, 30)
            pick.setCursor(Qt.CursorShape.PointingHandCursor)
            pick.setToolTip(key)
            pick.clicked.connect(lambda _=False, k=key: self._set_icon(k))
            self.icon_buttons[key] = pick
            grid.addWidget(pick)
        self.icon_custom = QLineEdit(self.base.icon if self.base.icon not in ICONS else "")
        self.icon_custom.setMaxLength(4)
        self.icon_custom.setPlaceholderText(tr("Autre : un caractère ou un emoji (Windows + point)"))
        self.icon_custom.textEdited.connect(lambda text: self._set_icon(text.strip() or "dot", typed=True))
        box = QVBoxLayout()
        box.setSpacing(8)
        box.addLayout(grid)
        box.addWidget(self.icon_custom)
        self._paint_icons()
        return box

    def _set_icon(self, value: str, typed: bool = False) -> None:
        self.icon = value
        if not typed:
            self.icon_custom.clear()
        self._paint_icons()

    def _paint_icons(self) -> None:
        for key, pick in self.icon_buttons.items():
            border = "2px solid #ffffff" if key == self.icon else "1px solid #164969"
            pick.setStyleSheet(
                f"QPushButton {{ background: #0d2740; color: #e6eef8; border: {border}; border-radius: 15px;"
                " padding: 0; font-size: 15px; }}"
            )

    # --- pages ----------------------------------------------------------------------------------------------
    def _build_timer(self) -> None:
        first = self.base.phases[0] if self.base.phases else Phase(seconds=300)
        page = QWidget()
        self.t_duration = DurationEdit(first.seconds)
        self.t_sound = SoundPlanEditor(self.service, first.sound)
        form = _form(page)
        form.addRow(tr("Durée"), self.t_duration)
        form.addRow(tr("Son de fin"), self.t_sound)
        self.stack.addWidget(page)

    def _build_sequence(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels([tr("Phase"), tr("Min"), tr("Sec"), tr("Focus"), tr("Son")])
        self.table.horizontalHeaderItem(3).setToolTip(
            tr("Phase de concentration (comptée dans le temps de concentration)")
        )
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        for column, width in ((1, 78), (2, 70), (3, 52)):  # narrow columns: the table never forces the dialog wider
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(column, width)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(44)  # room for the fields of a row
        self.table.setMinimumHeight(190)
        phases = (
            self.base.phases if self.base.kind == "sequence" else [Phase("Travail", 1500, True), Phase("Pause", 300)]
        )
        for phase in phases:
            self._add_phase(phase)
        self.repeat = QSpinBox()
        self.repeat.setRange(1, 99)
        self.repeat.setValue(self.base.repeat if self.base.kind == "sequence" else 1)
        self.auto = WrapCheck(tr("Enchaîner automatiquement les phases"))
        self.auto.setChecked(self.base.auto_advance)
        tools = flow(
            button(tr("Ajouter une phase"), slot=lambda: self._add_phase(Phase("Phase", 300))),
            button(tr("Supprimer"), slot=self._remove_phase),
            button("", slot=lambda: self._move_phase(-1), tip=tr("Monter la phase"), icon="up"),
            button("", slot=lambda: self._move_phase(1), tip=tr("Descendre la phase"), icon="down"),
            spacing=6,
        )  # wraps: a narrow dialog never gets wider because of this page
        layout.addWidget(self.table)
        layout.addLayout(tools)
        layout.addLayout(row(label(tr("Répéter"), muted=True), self.repeat, label("×", muted=True), None))
        layout.addWidget(self.auto)
        self.stack.addWidget(page)

    def _phase_sound_combo(self, sound_id: str) -> QComboBox:
        combo = QComboBox()
        combo.addItem(tr("Son par défaut"), DEFAULT_SOUND)
        combo.addItem(tr("Silencieux"), SILENT)
        for sound in self.service.library.all():
            combo.addItem(sound.name, sound.id)
        index = combo.findData(sound_id)
        combo.setCurrentIndex(max(0, index))
        return combo

    def _add_phase(self, phase: Phase, at: int | None = None) -> None:
        index = self.table.rowCount() if at is None else at
        self.table.insertRow(index)
        name = QLineEdit(phase.label)
        minutes, seconds = QSpinBox(), QSpinBox()
        minutes.setRange(0, 1440)
        seconds.setRange(0, 59)
        minutes.setValue(phase.seconds // 60)
        seconds.setValue(phase.seconds % 60)
        focus = QCheckBox()
        focus.setChecked(phase.focus)
        holder = QWidget()
        box = QHBoxLayout(holder)
        box.setContentsMargins(0, 0, 0, 0)
        box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(focus)
        combo = self._phase_sound_combo(phase.sound.sound_id)
        combo.setProperty("plan", phase.sound)
        for column, widget in enumerate((name, minutes, seconds, holder, combo)):
            self.table.setCellWidget(index, column, widget)

    def _selected_row(self) -> int:
        return self.table.currentRow() if self.table.currentRow() >= 0 else self.table.rowCount() - 1

    def _remove_phase(self) -> None:
        if self.table.rowCount() > 1 and self._selected_row() >= 0:
            self.table.removeRow(self._selected_row())

    def _move_phase(self, delta: int) -> None:
        index = self._selected_row()
        target = index + delta
        if index < 0 or not 0 <= target < self.table.rowCount():
            return
        phases = self._phases()
        phases[index], phases[target] = phases[target], phases[index]
        self.table.setRowCount(0)
        for phase in phases:
            self._add_phase(phase)
        self.table.setCurrentCell(target, 0)

    def _phases(self) -> list[Phase]:
        phases = []
        for r in range(self.table.rowCount()):
            name = self.table.cellWidget(r, 0).text().strip() or tr("Phase")
            seconds = self.table.cellWidget(r, 1).value() * 60 + self.table.cellWidget(r, 2).value()
            focus = self.table.cellWidget(r, 3).findChild(QCheckBox).isChecked()
            combo = self.table.cellWidget(r, 4)
            plan = replace(combo.property("plan") or SoundPlan(), sound_id=combo.currentData())
            phases.append(Phase(name, max(1, seconds), focus, False, plan))
        return phases

    def _build_pomodoro(self) -> None:
        p = self.base.params if self.base.kind == "pomodoro" else {}
        page = QWidget()
        self.p_values = {}
        form = _form(page)
        for key, text, default, high, suffix in (
            ("focus_min", "Concentration", 25, 240, " min"), ("short_min", "Pause courte", 5, 120, " min"),
            ("long_min", "Pause longue", 15, 240, " min"), ("long_every", "Pause longue après", 4, 12, " sessions"),
            ("cycles", "Nombre de sessions de concentration", 4, 24, ""),
        ):  # fmt: skip
            spin = QSpinBox()
            spin.setRange(1, high)
            spin.setSuffix(suffix)
            spin.setValue(int(p.get(key, default)))
            self.p_values[key] = spin
            form.addRow(tr(text), spin)
        self.p_auto = WrapCheck(tr("Enchaîner automatiquement les phases"))
        self.p_auto.setChecked(self.base.auto_advance)
        self.p_start = SoundPlanEditor(
            self.service,
            SoundPlan.from_dict(p.get("start_sound", {"sound_id": "builtin:bell", "max_seconds": 4})),
            loop=False,
        )
        self.p_end = SoundPlanEditor(
            self.service,
            SoundPlan.from_dict(p.get("end_sound", {"sound_id": "default", "max_seconds": 10})),
            loop=False,
        )
        form.addRow("", self.p_auto)
        form.addRow(tr("Son de début de pause"), self.p_start)
        form.addRow(tr("Son de fin de concentration"), self.p_end)
        self.stack.addWidget(page)

    def _build_nap(self) -> None:
        p = self.base.params if self.base.kind == "nap" else {}
        page = QWidget()
        form = _form(page)
        self.n_rest = QSpinBox()
        self.n_rest.setRange(1, 600)
        self.n_rest.setSuffix(" min")
        self.n_rest.setValue(int(p.get("rest_min", 30)))
        self.n_margin_on = WrapCheck(tr("Ajouter une marge d'endormissement"))
        self.n_margin = QSpinBox()
        self.n_margin.setRange(1, 120)
        self.n_margin.setSuffix(" min")
        margin = int(p.get("margin_min", 0))
        self.n_margin_on.setChecked(margin > 0)
        self.n_margin.setValue(margin or 10)
        self.n_ramp = QSpinBox()
        self.n_ramp.setRange(0, 600)
        self.n_ramp.setSuffix(" s")
        self.n_ramp.setValue(int(p.get("ramp_s", 30)))
        self.n_snooze = QSpinBox()
        self.n_snooze.setRange(0, 60)
        self.n_snooze.setSuffix(" min (0 = aucun)")
        self.n_snooze.setValue(int(p.get("snooze_min", 0)))
        self.n_sound = SoundPlanEditor(
            self.service,
            SoundPlan.from_dict(p.get("sound", {"sound_id": "builtin:sunrise", "loop": True, "max_seconds": 120})),
            loop=True,
        )
        self.n_summary = label("", role="accent", wrap=True)
        form.addRow(tr("Durée de repos souhaitée"), self.n_rest)
        form.addRow("", self.n_margin_on)
        form.addRow(tr("Marge d'endormissement"), self.n_margin)
        form.addRow(tr("Montée progressive du volume"), self.n_ramp)
        form.addRow(tr("Report de sonnerie"), self.n_snooze)
        form.addRow(tr("Son de réveil"), self.n_sound)
        form.addRow(self.n_summary)
        for widget in (self.n_rest, self.n_margin, self.n_ramp):
            widget.valueChanged.connect(self._nap_summary)
        self.n_margin_on.toggled.connect(self._nap_summary)
        self._nap_summary()
        self.stack.addWidget(page)

    def _nap_summary(self) -> None:
        self.n_margin.setEnabled(self.n_margin_on.isChecked())
        margin = self.n_margin.value() if self.n_margin_on.isChecked() else 0
        total = self.n_rest.value() + margin
        wake = datetime.now() + timedelta(minutes=total)
        self.n_summary.setText(
            tr("Endormissement : {m} min + repos : {r} min → sonnerie après {t} min (vers {w}).").format(
                m=margin, r=self.n_rest.value(), t=total, w=wake.strftime("%H:%M")
            )
            + " "
            + tr("JellyTimer ne détecte pas l'endormissement réel.")
        )

    # --- result ---------------------------------------------------------------------------------------------
    def program(self) -> Program:
        kind = self.kind.currentData()
        shell = replace(
            self.base,
            name=self.name.text().strip() or tr("Programme"),
            category=self.category.currentText().strip() or "Autres",
            description=self.description.text().strip(),
            color=self.color,
            icon=self.icon,
            favorite=self.favorite.isChecked(),
            kind=kind,
        )
        if kind == "timer":
            seconds = max(1, self.t_duration.seconds())
            shell.phases = [Phase(shell.name, seconds, False, False, self.t_sound.plan())]
            shell.repeat, shell.auto_advance, shell.params = 1, True, {}
        elif kind == "sequence":
            shell.phases = self._phases()
            shell.repeat, shell.auto_advance, shell.params = self.repeat.value(), self.auto.isChecked(), {}
        elif kind == "pomodoro":
            shell.auto_advance = self.p_auto.isChecked()
            params = {k: v.value() for k, v in self.p_values.items()}
            params.update(start_sound=self.p_start.plan().to_dict(), end_sound=self.p_end.plan().to_dict(), goal="")
            return pomodoro_from_params(shell, params)
        else:
            params = {
                "rest_min": self.n_rest.value(),
                "margin_min": self.n_margin.value() if self.n_margin_on.isChecked() else 0,
                "ramp_s": self.n_ramp.value(),
                "snooze_min": self.n_snooze.value(),
                "sound": self.n_sound.plan().to_dict(),
            }
            return nap_from_params(shell, params)
        return shell

    def accept(self) -> None:
        try:
            self.saved = self.service.save_program(self.program())
        except ValidationError as exc:
            inform(self, tr("Programme invalide"), str(exc), warning=True)
            return
        for editor in self.findChildren(SoundPlanEditor):
            editor.stop_preview()
        super().accept()


class RingWindow(QDialog):
    """The identifiable window shown when an alarm, a timer or a program rings."""

    def __init__(self, service, ring: RingInfo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.service, self.ring = service, ring
        self._tick_key = f"mascot-{ring.id}"
        self.setWindowTitle({"alarm": "JellyTimer — Alarme", "nap": "JellyTimer — Réveil"}.get(ring.kind, "JellyTimer"))
        self.setWindowIcon(app_icon())
        self.setWindowFlags(
            Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowCloseButtonHint
        )
        self.setMinimumWidth(340)
        # As on the home page: it floats, and a click turns the clock (with a ticking that stops with the window).
        mascot = MascotLabel("mascot-notification.png", 112, service.settings.animations)
        show_child(mascot, service.settings.illustrations)
        mascot.spun.connect(self._tick)
        title = label(ring.title)
        style_title(title, 26)
        title.setWordWrap(True)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        clock = label(datetime.now().strftime("%H:%M"), role="accent")
        style_title(clock, 20)
        clock.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body = label(ring.body, muted=True, wrap=True)
        body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        stop = button(tr("Arrêter"), "stop", self._stop)
        stop.setMinimumHeight(52)
        stop.setDefault(True)
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.addWidget(mascot, 0, Qt.AlignmentFlag.AlignHCenter)
        for widget in (title, clock, body):
            layout.addWidget(widget)
        layout.addWidget(stop)
        if ring.snooze_minutes:
            chips = QHBoxLayout()
            if ring.kind == "timer" and ring.repeat_seconds:
                layout.addWidget(label(tr("Relancer"), muted=True))
                for seconds in dict.fromkeys((ring.repeat_seconds, 300, 900)):  # its own length, then 5 and 15 min
                    chip = button(format_duration(seconds), "primary", lambda s=seconds: self._snooze(seconds=s))
                    if seconds == ring.repeat_seconds:
                        chip.setToolTip(tr("Relancer la même durée"))
                    chips.addWidget(chip)
            else:
                layout.addWidget(label(tr("Reporter de"), muted=True))
                for minutes in sorted({ring.snooze_minutes, 5, 10, 15}):
                    chips.addWidget(button(f"{minutes} min", "primary", lambda m=minutes: self._snooze(minutes=m)))
            layout.addLayout(chips)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        paint_backdrop(self, "fin-sonnerie.webp")

    def _tick(self) -> None:
        sound = ResolvedSound(asset("sounds", "clock.wav"), 0.6, 0, None)
        self.service.audio.preview(self._tick_key, sound, 100, False, 5)

    def _stop(self) -> None:
        self.service.stop_ring(self.ring.id)

    def _snooze(self, minutes: int | None = None, seconds: int | None = None) -> None:
        self.service.snooze_ring(self.ring.id, minutes, seconds)

    def closeEvent(self, event) -> None:  # noqa: N802 - closing the window stops the ring
        self.service.audio.stop(self._tick_key)
        self.service.stop_ring(self.ring.id)
        super().closeEvent(event)
