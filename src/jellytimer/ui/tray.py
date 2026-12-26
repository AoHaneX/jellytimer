"""Notification-area icon and its menu."""

from __future__ import annotations

from PySide6.QtCore import QObject
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from ..core.formatting import format_hms, format_when
from ..paths import asset
from .theme import tr


class TrayController(QObject):
    def __init__(self, ctx) -> None:
        super().__init__()
        self.ctx, self.service = ctx, ctx.service
        self.icon = QSystemTrayIcon(self._icon(), self)
        self.menu = QMenu()
        self.menu.aboutToShow.connect(self.rebuild)
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._activated)
        self.rebuild()

    @staticmethod
    def _icon() -> QIcon:
        icon = QIcon()
        for size in (16, 24, 32):
            icon.addFile(str(asset("branding", f"tray-{size}.png")))
        return icon

    def show(self) -> None:
        self.icon.show()

    def hide(self) -> None:
        self.icon.hide()

    def _activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.ctx.show_main()

    def message(self, title: str, text: str, ms: int = 7000) -> None:
        if self.icon.isVisible():
            self.icon.showMessage(title, text, self._icon(), ms)

    def update_tooltip(self) -> None:
        text = f"JellyTimer — {self.service.active_summary()}"
        if text != self.icon.toolTip():
            self.icon.setToolTip(text)

    def rebuild(self) -> None:
        s = self.service
        menu = self.menu
        menu.clear()
        menu.addAction(tr("Ouvrir JellyTimer"), self.ctx.show_main)
        shown = any(p.isVisible() for p in self.ctx.popups.values())
        minis = menu.addAction(
            tr("Masquer les mini-fenêtres") if shown else tr("Afficher les mini-fenêtres"), self.ctx.toggle_compact
        )
        minis.setEnabled(shown or bool(self.ctx.running_keys()))
        menu.addSeparator()

        active = s.timers.active()
        sub = menu.addMenu(tr("Minuteurs actifs ({n})").format(n=len(active) + len(s.runs)))
        for t in active:
            sub.addAction(f"{t.name} — {format_hms(s.timers.remaining_ms(t.id))}", lambda: self.ctx.goto("timers"))
        for r in s.runs.values():
            sub.addAction(f"{r.program.name} — {r.phase.label}", lambda: self.ctx.goto("pomodoro"))
        if sub.isEmpty():
            sub.addAction(tr("Aucun minuteur actif")).setEnabled(False)

        sub = menu.addMenu(tr("Prochaines alarmes"))
        for when, alarm in s.upcoming_alarms(5):
            sub.addAction(f"{alarm.name} — {format_when(when, s.clock.now())}", lambda: self.ctx.goto("alarms"))
        if sub.isEmpty():
            sub.addAction(tr("Aucune alarme programmée")).setEnabled(False)

        sub = menu.addMenu(tr("Démarrer un favori"))
        for program in s.favorites():
            sub.addAction(program.name, lambda p=program.id: self.ctx.run_program(p))
        if sub.isEmpty():
            sub.addAction(tr("Aucun programme favori")).setEnabled(False)

        stop = menu.addAction(tr("Arrêter les sonneries"), s.stop_all_rings)
        stop.setEnabled(bool(s.rings))
        menu.addSeparator()
        menu.addAction(tr("Quitter JellyTimer"), self.ctx.quit)
