"""Notification service (Qt side): ring windows, tray messages and in-app toasts, driven by service events."""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer

from ..services.events import Event, MissedAlarms, Notice, RingEnded, RingInfo, RingStarted
from .dialogs import RingWindow
from .theme import tr
from .widgets import inform


class Notifier(QObject):
    def __init__(self, ctx) -> None:
        super().__init__()
        self.ctx, self.service = ctx, ctx.service
        self.windows: dict[str, RingWindow] = {}
        self.service.add_listener(self.handle)

    def handle(self, event: Event) -> None:
        settings = self.service.settings
        if isinstance(event, RingStarted):
            ring = event.ring
            if ring.dialog and settings.own_notifications:
                self._open(ring)
            if settings.system_notifications:
                self.ctx.tray_message(ring.title, ring.body)
        elif isinstance(event, RingEnded):
            window = self.windows.pop(event.ring_id, None)
            if window:
                window.close()
            if event.reason == "timeout" and settings.system_notifications:
                self.ctx.tray_message("JellyTimer", tr("La sonnerie s'est arrêtée sans réponse de votre part."))
        elif isinstance(event, Notice):
            self.ctx.toast(event.text)
            if event.toast and event.level == "warning" and settings.system_notifications:
                self.ctx.tray_message("JellyTimer", event.text)
        elif isinstance(event, MissedAlarms):
            text = "\n".join(event.lines)
            if settings.system_notifications:
                self.ctx.tray_message(tr("Alarmes manquées"), text)
            if settings.own_notifications:
                # later, outside the service tick: the modal box runs its own event loop
                QTimer.singleShot(0, lambda: inform(self.ctx, tr("Alarmes manquées"), text, warning=True))

    def _open(self, ring: RingInfo) -> None:
        window = RingWindow(self.service, ring)
        offset = 28 * len(self.windows)
        self.windows[ring.id] = window
        window.show()
        window.move(window.x() + offset, window.y() + offset)
        window.raise_()
        window.activateWindow()
