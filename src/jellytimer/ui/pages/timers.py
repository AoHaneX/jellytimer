"""Timers page: several simultaneous countdowns."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFormLayout, QFrame, QLineEdit, QVBoxLayout, QWidget

from ...core.countdown import FINISHED, IDLE, PAUSED, RUNNING
from ...core.formatting import format_duration, format_hms
from ...core.timers import TimerItem
from ...models.program import Phase, Program
from ...models.sound import SoundPlan
from ..dialogs import _buttons
from ..theme import WARNING, paint_backdrop, tokens, tr
from ..widgets import (
    DigitLabel,
    DurationEdit,
    MenuEntry,
    Panel,
    SmallProgress,
    SoundPlanEditor,
    attach_menu,
    button,
    flow,
    inform,
    label,
    repolish,
    row,
)
from .base import KeyedRows, Page


class TimerEditDialog(QDialog):
    def __init__(self, service, item: TimerItem, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.service, self.item = service, item
        self.setWindowTitle(tr("Modifier le minuteur"))
        self.setMinimumWidth(360)
        self.name = QLineEdit(item.name)
        self.duration = DurationEdit(item.countdown.duration_ms // 1000)
        self.duration.setEnabled(item.state == IDLE)
        self.duration.setToolTip(tr("La durée ne peut être modifiée que lorsque le minuteur est arrêté."))
        self.sound = SoundPlanEditor(service, item.sound)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        form.addRow(tr("Nom"), self.name)
        form.addRow(tr("Durée"), self.duration)
        form.addRow(tr("Son de fin"), self.sound)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(_buttons(self))

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        paint_backdrop(self, "minuteur-edition.webp")

    def accept(self) -> None:
        self.service.update_timer(self.item.id, self.name.text(), self.sound.plan(), self.duration.seconds())
        self.sound.stop_preview()
        super().accept()


class TimerCard(QFrame):
    def __init__(self, ctx, item: TimerItem) -> None:
        super().__init__()
        self.ctx, self.service, self.timer_id = ctx, ctx.service, item.id
        self.setObjectName("card")
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.name = label("", role="section", wrap=True)
        self.state_label = label("", muted=True, wrap=False)
        self.digits = DigitLabel("00:00", 64)
        self.progress = SmallProgress()
        self.end_label = label("", muted=True, wrap=False)
        self.main = button("", "action", lambda: self.service.timer_action(self.timer_id, "toggle"))
        self.main.setMinimumWidth(130)
        self.stop = button(
            tr("Arrêter"),
            "stop",
            slot=lambda: self.service.timer_action(self.timer_id, "stop"),
            tip=tr("Arrêter et revenir à la durée initiale"),
        )
        self.reset = button(
            "",
            slot=lambda: self.service.timer_action(self.timer_id, "restart"),
            tip=tr("Réinitialiser (relance le décompte s'il tournait)"),
            icon="undo",
        )
        edit = button("", slot=self._edit, tip=tr("Modifier le nom, la durée et le son"), icon="edit")
        save = button("", slot=self._save_program, tip=tr("Enregistrer ce minuteur comme programme"), icon="save")
        compact = button(
            "",
            slot=lambda: ctx.open_compact("timer", self.timer_id),
            tip=tr("Ouvrir dans une mini-fenêtre"),
            icon="external",
        )
        remove = button(
            "",
            "danger",
            lambda: self.service.timer_action(self.timer_id, "remove"),
            tip=tr("Supprimer ce minuteur"),
            icon="delete",
        )
        for b in (edit, save, compact, remove, self.reset):
            b.setFixedWidth(44)
        controls = flow(self.main, self.stop, self.reset)
        tools = row(edit, save, compact, remove, None, spacing=6)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        layout.addWidget(self.name)
        layout.addWidget(self.digits)
        layout.addLayout(row(self.state_label, None, self.end_label))
        layout.addWidget(self.progress)
        layout.addLayout(controls)
        layout.addLayout(tools)
        attach_menu(self, self._menu)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.service.selected_timer_id = self.timer_id
        super().mousePressEvent(event)

    def _menu(self) -> list[MenuEntry]:
        """Right click: every action of the card's buttons, whatever state the timer is in."""
        item = self.service.timers.items.get(self.timer_id)
        state = item.state if item else IDLE
        act = self.service.timer_action
        main = {IDLE: "Démarrer", RUNNING: "Pause", PAUSED: "Reprendre", FINISHED: "Relancer"}[state]
        return [
            (tr(main), lambda: act(self.timer_id, "toggle"), True),
            (tr("Arrêter"), lambda: act(self.timer_id, "stop"), state in (RUNNING, PAUSED)),
            (tr("Réinitialiser"), lambda: act(self.timer_id, "restart"), True),
            None,
            (tr("Modifier"), self._edit, True),
            (tr("Enregistrer comme programme"), self._save_program, True),
            (tr("Ouvrir dans une mini-fenêtre"), lambda: self.ctx.open_compact("timer", self.timer_id), True),
            None,
            (tr("Supprimer"), lambda: act(self.timer_id, "remove"), True),
        ]

    def _edit(self) -> None:
        item = self.service.timers.items.get(self.timer_id)
        if item:
            TimerEditDialog(self.service, item, self).exec()

    def _save_program(self) -> None:
        item = self.service.timers.items.get(self.timer_id)
        if item is None:
            return
        seconds = item.countdown.duration_ms // 1000
        program = Program(name=item.name, category="Autres", kind="timer",
                          phases=[Phase(item.name, seconds, False, False, replace(item.sound))])  # fmt: skip
        self.service.save_program(program)
        self.ctx.toast(tr("Programme « {n} » créé ({d}).").format(n=item.name, d=format_duration(seconds)))

    def update_item(self, item: TimerItem) -> None:
        s = self.service
        self.name.setText(item.name)
        remaining = s.timers.remaining_ms(item.id)
        self.digits.set_text(format_hms(remaining))
        self.progress.set_fraction(item.countdown.progress(s.clock) if item.state != IDLE else 0)
        state = item.state
        self.state_label.setText(
            {IDLE: tr("Prêt"), RUNNING: tr("En cours"), PAUSED: tr("En pause"), FINISHED: tr("Terminé")}[state]
        )
        self.digits.set_color({FINISHED: WARNING, PAUSED: tokens("text.secondary")}.get(state, tokens("text.primary")))
        end = s.timers.end_time(item.id)
        show_end = s.settings.show_end_time and end is not None
        self.end_label.setText(tr("Fin estimée à {t}").format(t=end.strftime("%H:%M:%S")) if show_end else "")
        self.main.setText(
            {IDLE: tr("Démarrer"), RUNNING: tr("Pause"), PAUSED: tr("Reprendre"), FINISHED: tr("Relancer")}[state]
        )
        self.stop.setEnabled(state in (RUNNING, PAUSED))
        selected = s.selected_timer_id == item.id
        if self.property("selected") != selected or self.property("state") != state:
            self.setProperty("selected", selected)
            self.setProperty("state", state)
            repolish(self)


QUICK_MINUTES = (5, 10, 12, 20, 30, 60)  # "Démarrage rapide" presets


class TimersPage(Page):
    key = "timers"

    def __init__(self, ctx) -> None:
        super().__init__(
            ctx, tr("Minuteurs"), tr("Plusieurs minuteurs peuvent tourner en même temps, même fenêtre réduite.")
        )
        create = Panel(tr("Nouveau minuteur"))
        self.name = QLineEdit()
        self.name.setPlaceholderText(tr("Nom (facultatif)"))
        self.duration = DurationEdit(300)
        self.sound = SoundPlanEditor(self.service, SoundPlan(max_seconds=30))
        self.sound.setVisible(False)
        self.sound_toggle = button(tr("Son…"), slot=lambda: self.sound.setVisible(not self.sound.isVisible()))
        create.add(self.name)
        create.add(row(self.duration, None))
        create.add(flow(button(tr("Créer et démarrer"), "action", lambda: self._create(True)),
                        button(tr("Créer sans démarrer"), slot=lambda: self._create(False)), self.sound_toggle))  # fmt: skip
        create.add(self.sound)
        create.add(label(tr("Démarrage rapide"), muted=True))
        create.add(
            flow(*(button(f"{m} min" if m < 60 else "1 h", "chip", lambda m=m: self._quick(m)) for m in QUICK_MINUTES))
        )
        self.col.addWidget(create)
        self.empty = label(
            tr("Aucun minuteur pour l'instant. Créez-en un ci-dessus ou lancez un programme."), muted=True
        )
        self.col.addWidget(self.empty)
        self.list = QVBoxLayout()
        self.list.setSpacing(12)
        self.col.addLayout(self.list)
        self.rows = KeyedRows(self.list, self._make)
        self.finish()

    def _make(self, key, item):
        card = TimerCard(self.ctx, item)
        return card, card.update_item

    def _create(self, start: bool) -> None:
        seconds = self.duration.seconds()
        if seconds < 1:
            inform(self, tr("Durée invalide"), tr("Choisissez une durée d'au moins une seconde."), warning=True)
            return
        name = self.name.text().strip() or tr("Minuteur {d}").format(d=format_duration(seconds))
        self.service.create_timer(name, seconds, self.sound.plan(), start)
        self.name.clear()

    def _quick(self, minutes: int) -> None:
        self.service.create_timer(tr("Minuteur {m} min").format(m=minutes), minutes * 60)

    def on_show(self) -> None:
        self.sound.reload_sounds()
        self.update_live()

    def update_live(self) -> None:
        items = list(self.service.timers.items.values())
        self.empty.setVisible(not items)
        self.rows.sync([(i.id, i) for i in items])
