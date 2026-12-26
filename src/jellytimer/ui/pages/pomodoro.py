"""Pomodoro page: focus profiles and the running session."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QLineEdit

from ...core import programs as run_state
from ...core.formatting import format_hms
from ...core.programs import ProgramRun
from ...models.program import Program
from ..dialogs import ProgramDialog
from ..theme import WARNING, tokens, tr
from ..widgets import DigitLabel, MenuEntry, Panel, SmallProgress, WrapCheck, ask, attach_menu, button, flow, label, row
from .base import Page


class PomodoroPage(Page):
    key = "pomodoro"

    def __init__(self, ctx) -> None:
        super().__init__(
            ctx,
            tr("Pomodoro"),
            tr("Concentration, pauses courtes et longues : durées et cycles entièrement réglables."),
        )
        profile = Panel(tr("Profil"))
        self.combo = QComboBox()
        self.combo.currentIndexChanged.connect(self._profile_changed)
        self.only = label("", role="section", wrap=False)  # stands in for the choice while there is a single profile
        self.summary = label("", muted=True, wrap=True)
        self.goal = QLineEdit()
        self.goal.setPlaceholderText(tr("Objectif ou nom de la session (facultatif)"))
        self.goal.setMaxLength(120)
        self.auto = WrapCheck(tr("Enchaîner automatiquement les phases"))
        self.auto.toggled.connect(self._auto_toggled)
        self.start = button(tr("Démarrer une session"), "action", self._start)
        self.start.setMinimumHeight(44)
        profile.add(self.combo)
        profile.add(self.only)
        profile.add(flow(button(tr("Nouveau"), slot=self._new), button(tr("Modifier"), slot=self._edit),
                         button(tr("Dupliquer"), slot=self._duplicate), button(tr("Supprimer"), "danger", self._delete)))  # fmt: skip
        profile.add(self.summary)
        profile.add(self.goal)
        profile.add(self.auto)
        profile.add(row(self.start, None))
        attach_menu(profile, self._profile_menu)
        self.col.addWidget(profile)

        self.run_panel = Panel()
        self.phase = label("", role="section")
        self.cycle = label("", muted=True)
        self.goal_label = label("", role="accent")
        self.digits = DigitLabel("25:00", 80)
        self.progress = SmallProgress()
        self.toggle = button("", "action", self._toggle)
        self.toggle.setMinimumWidth(110)
        self.next = button(
            tr("Phase suivante"),
            slot=self._skip,
            tip=tr("Terminer la phase en cours maintenant (la dernière termine la session)"),
        )
        self.cont = button(tr("Continuer"), "primary", self._continue)
        self.reset = button(
            tr("Réinitialiser"), "danger", self._reset, tip=tr("Abandonner la session (enregistrée comme annulée)")
        )
        self.compact = button(
            "", slot=lambda: ctx.open_compact("run"), tip=tr("Ouvrir dans une mini-fenêtre"), icon="external"
        )
        self.run_panel.add(row(self.phase, None, self.cycle))
        self.run_panel.add(self.goal_label)
        self.run_panel.add(self.digits)
        self.run_panel.add(self.progress)
        self.compact.setFixedWidth(44)
        self.run_panel.add(flow(self.toggle, self.cont, self.next, self.reset, self.compact))
        attach_menu(self.run_panel, self._run_menu)
        self.run_panel.hide()
        self.col.addWidget(self.run_panel)
        self.finish()
        self._loading = False

    # --- profiles -------------------------------------------------------------------------------------------
    def _profiles(self) -> list[Program]:
        return [p for p in self.service.programs if p.kind == "pomodoro"]

    def _current(self) -> Program | None:
        profiles = self._profiles()
        index = self.combo.currentIndex()
        return profiles[index] if 0 <= index < len(profiles) else None

    def on_show(self) -> None:
        self._load_profiles()
        self.update_live()

    def _load_profiles(self, select_id: str = "") -> None:
        self._loading = True
        current = self._current()
        keep = select_id or (current.id if current else "")
        self.combo.clear()
        for program in self._profiles():
            self.combo.addItem(program.name, program.id)
        index = self.combo.findData(keep)
        self.combo.setCurrentIndex(max(0, index))
        profiles = self._profiles()
        self.combo.setVisible(len(profiles) > 1)  # no choice to make with one profile: show its name instead
        self.only.setVisible(len(profiles) == 1)
        self.only.setText(profiles[0].name if len(profiles) == 1 else "")
        self._loading = False
        self._profile_changed()

    def _profile_changed(self) -> None:
        if self._loading:
            return
        profile = self._current()
        self.start.setEnabled(profile is not None)
        if profile is None:
            self.summary.setText(tr("Aucun profil Pomodoro : créez-en un."))
            return
        p = profile.params
        self.summary.setText(
            tr(
                "{f} min de concentration · {s} min de pause courte · {l} min de pause longue toutes les {e} sessions · "
                "{c} sessions"
            ).format(
                f=p.get("focus_min", 25),
                s=p.get("short_min", 5),
                l=p.get("long_min", 15),
                e=p.get("long_every", 4),
                c=p.get("cycles", 4),
            )
        )
        self.auto.blockSignals(True)
        self.auto.setChecked(profile.auto_advance)
        self.auto.blockSignals(False)

    def _auto_toggled(self, on: bool) -> None:
        profile = self._current()
        if profile and profile.auto_advance != on:
            profile.auto_advance = on
            self.service.save_program(profile)

    def _profile_menu(self) -> list[MenuEntry]:
        has = self._current() is not None
        return [
            (tr("Démarrer une session"), self._start, has and self._run() is None),
            None,
            (tr("Nouveau"), self._new, True),
            (tr("Modifier"), self._edit, has),
            (tr("Dupliquer"), self._duplicate, has),
            None,
            (tr("Supprimer"), self._delete, has),
        ]

    def _run_menu(self) -> list[MenuEntry]:
        run = self._run()
        waiting = bool(run and run.state == run_state.WAITING)
        paused = bool(run and run.state == run_state.PAUSED)
        return [
            (tr("Continuer") if waiting else (tr("Reprendre") if paused else tr("Pause")),
             self._continue if waiting else self._toggle, True),
            (tr("Terminer") if run and run.on_last_phase else tr("Phase suivante"), self._skip, not waiting),
            (tr("Ouvrir dans une mini-fenêtre"), lambda: self.ctx.open_compact("run"), True),
            None,
            (tr("Réinitialiser"), self._reset, True),
        ]  # fmt: skip

    def _new(self) -> None:
        dialog = ProgramDialog(self.service, None, "pomodoro", self)
        if dialog.exec():
            self._load_profiles(dialog.saved.id)

    def _edit(self) -> None:
        profile = self._current()
        if profile:
            dialog = ProgramDialog(self.service, profile, "pomodoro", self)
            if dialog.exec():
                self._load_profiles(dialog.saved.id)

    def _duplicate(self) -> None:
        profile = self._current()
        copy = self.service.duplicate_program(profile.id) if profile else None
        if copy:
            self._load_profiles(copy.id)

    def _delete(self) -> None:
        profile = self._current()
        if profile and ask(
            self, tr("Supprimer le profil"), tr("Supprimer « {n} » ?").format(n=profile.name), tr("Supprimer")
        ):
            self.service.delete_program(profile.id)
            self._load_profiles()

    # --- session --------------------------------------------------------------------------------------------
    def _run(self) -> ProgramRun | None:
        return next((r for r in self.service.runs.values() if r.program.kind == "pomodoro"), None)

    def _start(self) -> None:
        profile = self._current()
        if profile and self._run() is None:
            self.service.run_program(profile.id, self.goal.text())

    def _toggle(self) -> None:
        run = self._run()
        if run:
            self.service.run_action(run.id, "toggle")

    def _continue(self) -> None:
        run = self._run()
        if run:
            self.service.run_action(run.id, "continue")

    def _skip(self) -> None:
        run = self._run()
        if run:
            self.service.run_action(run.id, "skip")

    def _reset(self) -> None:
        run = self._run()
        if run and ask(self, tr("Réinitialiser la session"), tr("Abandonner la session en cours ?"), tr("Abandonner")):
            self.service.run_action(run.id, "cancel")

    def update_live(self) -> None:
        run = self._run()
        self.run_panel.setVisible(run is not None)
        self.start.setEnabled(run is None and self._current() is not None)
        if run is None:
            return
        waiting = run.state == run_state.WAITING
        remaining = run.phase.seconds * 1000 if waiting else run.countdown.remaining_ms(self.service.clock)
        self.phase.setText(run.phase.label)
        current, total = run.cycle()
        self.cycle.setText(tr("Session {c}/{t}").format(c=current, t=total))
        self.goal_label.setText(run.goal)
        self.digits.set_text(format_hms(remaining))
        self.digits.set_color(
            WARNING
            if waiting
            else (tokens("text.secondary") if run.state == run_state.PAUSED else tokens("text.primary"))
        )
        self.progress.set_fraction(0 if waiting else run.countdown.progress(self.service.clock))
        self.toggle.setText(tr("Reprendre") if run.state == run_state.PAUSED else tr("Pause"))
        self.toggle.setVisible(not waiting)
        self.cont.setVisible(waiting)
        self.next.setEnabled(not waiting)
        self.next.setText(tr("Terminer") if run.on_last_phase else tr("Phase suivante"))
