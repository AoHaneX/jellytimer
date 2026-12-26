"""What the assistant API may do to the windows: the mini windows, a refresh, the state of the clock."""

from __future__ import annotations

from typing import Any

from .main_window import MainWindow

_STALE_NS = 5_000_000_000  # a clock that has not ticked for 5 s is not running


class WindowPort:
    def __init__(self, window: MainWindow) -> None:
        self.window = window

    def show_popup(self, key: str) -> bool:
        self.window.show_popup(key)
        return key in self.window.popups

    def hide_popup(self, key: str) -> None:
        popup = self.window.popups.get(key)
        if popup is not None:
            popup.close()

    def popup_open(self, key: str) -> bool:
        popup = self.window.popups.get(key)
        return popup is not None and popup.isVisible()

    def dismiss_popup(self, key: str) -> None:
        self.window.dismiss_popup(key)

    def refresh(self) -> None:
        self.window.refresh_all()

    def apply_settings(self) -> None:
        self.window.apply_settings()
        self.window.refresh_all()

    def engine_running(self) -> bool:
        window = self.window
        if window.quitting or not window.tick_timer.isActive():
            return False
        last = window.service.last_tick_ns
        return last == 0 or window.service.clock.mono_ns() - last < _STALE_NS  # 0: first tick not yet due

    def describe(self) -> dict[str, Any]:
        window = self.window
        return {"visible": window.isVisible() and not window.isMinimized(), "tray": window.tray_available}
