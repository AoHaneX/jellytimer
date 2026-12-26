"""Alarms page."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QToolTip, QVBoxLayout, QWidget

from ...core.formatting import format_when
from ...models.alarm import REPEAT_LABELS, WEEKDAYS, Alarm
from ..dialogs import AlarmDialog
from ..theme import style_title, tr
from ..widgets import MenuEntry, Panel, Switch, ask, attach_menu, button, label, repolish, row
from .base import KeyedRows, Page


def repeat_text(alarm: Alarm) -> str:
    if alarm.repeat == "days":
        names = {tuple(range(7)): "Tous les jours", (0, 1, 2, 3, 4): "Jours ouvrés", (5, 6): "Week-end"}
        return (
            tr(names[tuple(alarm.days)])
            if tuple(alarm.days) in names
            else ", ".join(tr(WEEKDAYS[d]) for d in alarm.days)
        )
    if alarm.repeat == "dates":
        dates = [d.strftime("%d/%m/%Y") for d in alarm.on_dates]
        return ", ".join(dates[:2]) + (f" (+{len(dates) - 2})" if len(dates) > 2 else "")
    if alarm.repeat == "once" and alarm.date and not alarm.is_next_occurrence:  # only a day the user chose
        return datetime.fromisoformat(alarm.date).strftime("%d/%m/%Y")
    return tr(REPEAT_LABELS[alarm.repeat])


class DayDot(QLabel):
    """A week day dot that can be clicked to tick or untick that day."""

    clicked = Signal()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class AlarmRow(QFrame):
    """One alarm card, in the manner of phone clocks: big time on the left, the switch with its date under it on the
    right, then the name, the week days as clickable dots, and finally the next ring with the edit / copy / delete
    buttons."""

    def __init__(self, ctx, alarm: Alarm) -> None:
        super().__init__()
        self.ctx, self.service, self.alarm_id = ctx, ctx.service, alarm.id
        self.setObjectName("card")
        self.switch = Switch()
        self.switch.setToolTip(tr("Activer ou désactiver l'alarme"))
        self.switch.setAccessibleName(tr("Activer ou désactiver l'alarme"))
        self.switch.toggled.connect(self._toggled)
        self.time = label("")
        style_title(self.time, 34)
        self.detail = label("", muted=True, wrap=True)
        self.detail.setMinimumWidth(120)  # wraps between dates, never inside "Une seule fois"
        self.detail.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.name = label("", role="section", wrap=True)
        self.dots = QWidget()
        dots = row(spacing=4)
        self.dots.setLayout(dots)
        self.day_labels = []
        for index, short in enumerate(WEEKDAYS):
            day = DayDot(tr(short)[0])
            day.setFixedSize(26, 26)
            day.setAlignment(Qt.AlignmentFlag.AlignCenter)
            day.setProperty("role", "day")
            day.setToolTip(tr(short))
            day.setCursor(Qt.CursorShape.PointingHandCursor)
            day.clicked.connect(lambda i=index: self._toggle_day(i))
            self.day_labels.append(day)
            dots.addWidget(day)
        dots.addStretch(1)
        self.next = label("", role="accent", wrap=True)
        buttons = row(None, spacing=4)
        for name, tip, slot in (("edit", "Modifier", self._edit), ("copy", "Dupliquer", self._duplicate)):
            buttons.addWidget(self._tool(name, tip, slot))
        buttons.addWidget(self._tool("delete", "Supprimer", self._delete, "danger"))
        side = QVBoxLayout()  # the switch with, right under it and aligned to it, what the alarm repeats on
        side.setSpacing(2)
        side.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignRight)
        side.addWidget(self.detail, 0, Qt.AlignmentFlag.AlignRight)
        top = row(self.time, None, spacing=10)
        top.addLayout(side)
        top.setAlignment(self.time, Qt.AlignmentFlag.AlignTop)
        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        bottom.addWidget(self.next, 1)
        bottom.addLayout(buttons)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(6)
        layout.addLayout(top)
        layout.addWidget(self.name)
        layout.addWidget(self.dots)
        layout.addLayout(bottom)
        attach_menu(self, self._menu)

    def _menu(self) -> list[MenuEntry]:
        alarm = self._alarm()
        enabled = bool(alarm and alarm.enabled)
        return [
            (tr("Désactiver") if enabled else tr("Activer"), lambda: self.switch.setChecked(not enabled), True),
            None,
            (tr("Modifier"), self._edit, True),
            (tr("Dupliquer"), self._duplicate, True),
            None,
            (tr("Supprimer"), self._delete, True),
        ]

    @staticmethod
    def _tool(icon, tip, slot, role=""):
        b = button("", role, slot, tip=tr(tip), icon=icon)
        b.setFixedWidth(36)
        return b

    def _alarm(self) -> Alarm | None:
        return next((a for a in self.service.alarms if a.id == self.alarm_id), None)

    def _toggled(self, on: bool) -> None:
        alarm = self._alarm()
        if alarm and alarm.enabled != on and not self.service.set_alarm_enabled(alarm.id, on):
            self.switch.blockSignals(True)  # nothing left to ring for: the switch goes back, and we say why
            self.switch.setChecked(False)
            self.switch.blockSignals(False)
            if ask(
                self,
                tr("Alarme sans date à venir"),
                tr("Toutes les dates de cette alarme sont passées. Modifier ses dates pour l'activer ?"),
                tr("Modifier"),
                tr("Plus tard"),
            ):
                self._edit()

    def _toggle_day(self, index: int) -> None:
        alarm = self._alarm()
        if alarm is None or alarm.repeat != "days":
            return
        days = sorted(set(alarm.days) ^ {index})
        if not days:
            QToolTip.showText(
                self.day_labels[index].mapToGlobal(self.day_labels[index].rect().center()),
                tr("Gardez au moins un jour, ou désactivez l'alarme."),
                self,
            )
            return
        self.update_alarm(self.service.save_alarm(replace(alarm, days=days)))  # now, not at the next page tick

    def _edit(self) -> None:
        alarm = self._alarm()
        if alarm:
            AlarmDialog(self.service, alarm, self).exec()

    def _duplicate(self) -> None:
        self.service.duplicate_alarm(self.alarm_id)

    def _delete(self) -> None:
        alarm = self._alarm()
        if alarm and ask(
            self, tr("Supprimer l'alarme"), tr("Supprimer « {n} » ?").format(n=alarm.name), tr("Supprimer")
        ):
            self.service.delete_alarm(alarm.id)

    def update_alarm(self, alarm: Alarm) -> None:
        self.time.setText(alarm.time)
        self.name.setText(alarm.name + (f" — {alarm.description}" if alarm.description else ""))
        named = {tuple(range(7)), (0, 1, 2, 3, 4), (5, 6)}
        weekly = alarm.repeat == "days" and tuple(alarm.days) not in named
        self.detail.setText(tr("Chaque semaine") if weekly else repeat_text(alarm))
        self.dots.setVisible(alarm.repeat == "days")
        for index, day in enumerate(self.day_labels):
            day.setProperty("on", index in alarm.days)
            repolish(day)
        nxt = self.service.next_alarm_of(alarm)
        self.next.setText(
            tr("Prochaine : ") + format_when(nxt, datetime.now()) if nxt and alarm.enabled else tr("Désactivée")
        )
        self.time.setEnabled(alarm.enabled)
        self.name.setEnabled(alarm.enabled)
        if self.switch.isChecked() != alarm.enabled:
            self.switch.blockSignals(True)
            self.switch.setChecked(alarm.enabled)
            self.switch.blockSignals(False)


class AlarmsPage(Page):
    key = "alarms"

    def __init__(self, ctx) -> None:
        super().__init__(
            ctx,
            tr("Alarmes"),
            tr("Elles sonnent tant que JellyTimer est lancé, y compris dans la zone de notification."),
        )
        bar = row(button(tr("Nouvelle alarme"), "action", self._new), None)
        self.col.addLayout(bar)
        self.empty = label(tr("Aucune alarme. Créez-en une avec « Nouvelle alarme »."), muted=True)
        self.col.addWidget(self.empty)
        self.list = QVBoxLayout()
        self.list.setSpacing(10)
        self.col.addLayout(self.list)
        self.rows = KeyedRows(self.list, self._make)
        self.missed = Panel(tr("Alarmes manquées récemment"))
        self.missed_text = label("", muted=True, wrap=True)
        self.missed_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.missed.add(self.missed_text)
        self.missed.add(row(button(tr("Effacer cette liste"), slot=self._clear_missed), None))
        self.col.addWidget(self.missed)
        policy = label(
            tr("JellyTimer ne peut pas sonner si l'ordinateur est éteint ou si l'application est fermée."),
            muted=True,
            wrap=True,
        )
        self.policy = policy
        self.col.addWidget(policy)
        self.finish()

    def _make(self, key, alarm):
        row_widget = AlarmRow(self.ctx, alarm)
        return row_widget, row_widget.update_alarm

    def _new(self) -> None:
        AlarmDialog(self.service, None, self).exec()

    def _clear_missed(self) -> None:
        self.service.missed_log.clear()
        self.service.db.kv_set("missed_log", [])

    def on_show(self) -> None:
        self.update_live()

    def update_live(self) -> None:
        alarms = sorted(self.service.alarms, key=lambda a: a.time)
        self.empty.setVisible(not alarms)
        self.rows.sync([(a.id, a) for a in alarms])
        log = self.service.missed_log
        self.missed.setVisible(bool(log))
        self.missed_text.setText("\n".join(reversed(log[-8:])))
