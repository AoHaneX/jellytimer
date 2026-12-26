"""Main window: title bar, pages, bottom tab bar, tick loop, tray, shortcuts. It is the ``ctx`` the pages talk to."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QCursor, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QSizeGrip,
    QSizePolicy,
    QStackedWidget,
    QSystemTrayIcon,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..core.countdown import RUNNING
from ..core.stopwatch import IDLE as SW_IDLE
from ..core.stopwatch import RUNNING as SW_RUNNING
from ..core.timers import TimerItem
from ..models.settings import SHORTCUT_ACTIONS
from ..platform.autostart import Autostart
from ..platform.hotkeys import GlobalHotkeys
from ..platform.winapi import set_topmost as winapi_set_topmost
from ..services.app_service import JellyTimerService
from .bubble import SpeechBubble
from .drawer import Drawer
from .notifier import Notifier
from .pages.alarms import AlarmsPage
from .pages.history import HistoryPage
from .pages.home import HomePage
from .pages.nap import NapPage
from .pages.pomodoro import PomodoroPage
from .pages.settings import SettingsPage
from .pages.sounds import SoundsPage
from .pages.stopwatch import StopwatchPage
from .pages.timers import TimersPage
from .popup import STOPWATCH_KEY, RunPopup, run_key, timer_key
from .seascape import Seascape, SeascapeAnimator
from .theme import app_icon, backdrop, nav_icon, paint_window, style_title, tr
from .tray import TrayController
from .widgets import ask, repolish, tool_button

NAV = [
    ("home", "Accueil"),
    ("timers", "Minuteurs"),
    ("stopwatch", "Chronomètre"),
    ("alarms", "Alarmes"),
    ("pomodoro", "Pomodoro"),
    ("nap", "Sieste"),
    ("sounds", "Bibliothèque de sons"),
    ("history", "Historique"),
    ("settings", "Paramètres"),
]
SHORT = {"stopwatch": "Chrono"}  # tab labels that would not fit under a 26 px icon
PAGES = [
    HomePage,
    TimersPage,
    StopwatchPage,
    AlarmsPage,
    PomodoroPage,
    NapPage,
    SoundsPage,
    HistoryPage,
    SettingsPage,
]


class TitleBar(QWidget):
    """Drag the frameless window by its title bar (the system handles the move, snapping included)."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("titlebar")

    def mousePressEvent(self, event) -> None:  # noqa: N802
        handle = self.window().windowHandle()
        if event.button() == Qt.MouseButton.LeftButton and handle is not None:
            handle.startSystemMove()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        win = self.window()
        win.showNormal() if win.isMaximized() else win.showMaximized()


class MainWindow(QWidget):
    """A small frameless window (phone-sized, like OctoTap): title bar, one page, a bottom tab bar."""

    MIN_SIZE = (360, 480)

    def __init__(self, service: JellyTimerService, autostart: Autostart, tray_wanted: bool = True) -> None:
        super().__init__()
        self.service, self.autostart = service, autostart
        self.hotkey_problems: dict[str, str] = {}
        self.hotkeys: GlobalHotkeys | None = None  # set by the bootstrap; absent in tests and in the self-test
        self.quitting = False
        self.setWindowTitle("JellyTimer")
        self.setWindowIcon(app_icon())
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMinimumSize(*self.MIN_SIZE)
        self.resize(400, 700)
        self.sea = SeascapeAnimator(
            self, Seascape(backdrop), lambda: service.settings.animations and service.settings.illustrations
        )

        self.popups: dict[str, RunPopup] = {}  # before the tray: its menu asks which mini windows are open
        self.tray: TrayController | None = None
        if tray_wanted and QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = TrayController(self)
            self.tray.show()
        self.tray_available = self.tray is not None

        # title bar
        logo = QLabel()
        logo.setPixmap(app_icon().pixmap(24, 24))
        name = QLabel("JellyTimer")
        style_title(name, 18)
        self.pin = tool_button("pin", tr("Garder au premier plan"), checkable=True)
        self.pin.setChecked(service.settings.pinned)
        self.pin.toggled.connect(self.set_pinned)
        self.gear = tool_button("settings", tr("Paramètres"), lambda: self.goto("settings"))
        header = QHBoxLayout(titlebar := TitleBar())
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(4)
        header.addWidget(logo)
        header.addWidget(name)
        header.addStretch(1)
        for btn in (
            self.pin,
            self.gear,
            tool_button("minimize", tr("Réduire"), self.showMinimized),
            tool_button("close", tr("Fermer"), self.close),
        ):
            header.addWidget(btn)

        # pages
        self.stack = QStackedWidget()
        self.pages: dict[str, QWidget] = {}
        for cls in PAGES:
            page = cls(self)
            self.pages[cls.key] = page
            self.stack.addWidget(page)

        # bottom tab bar: five sections, the others behind "Plus"
        self.nav: dict[str, QToolButton] = {}
        bar = QHBoxLayout()
        bar.setSpacing(2)
        for key, text in NAV[:5]:
            btn = QToolButton()
            btn.setProperty("role", "tab")
            btn.setCheckable(True)
            btn.setText(tr(SHORT.get(key, text)))
            btn.setToolTip(tr(text))
            btn.setIcon(nav_icon(key))
            btn.setIconSize(QSize(26, 26))
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, k=key: self.goto(k))
            self.nav[key] = btn
            bar.addWidget(btn)
        more = QToolButton()
        more.setProperty("role", "tab")
        more.setCheckable(True)
        more.setText(tr("Plus"))
        more.setIcon(nav_icon("programs"))
        more.setIconSize(QSize(26, 26))
        more.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        more.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.clicked.connect(lambda _=False: self.toggle_drawer())
        self.nav["more"] = more
        bar.addWidget(more)
        self.tabbar = QWidget()
        self.tabbar.setObjectName("tabbar")
        self.tabbar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.tabbar.setLayout(bar)
        bar.setContentsMargins(4, 4, 4, 4)

        grip = QSizeGrip(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 6)
        layout.setSpacing(6)
        layout.addWidget(titlebar)
        layout.addWidget(self.stack, 1)
        layout.addWidget(self.tabbar)
        layout.addWidget(grip, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
        layout.setSpacing(4)
        self._titlebar = titlebar
        self.drawer = Drawer(
            self,
            [(key, tr(text)) for key, text in NAV[5:]],
            self.goto,
            lambda: self.sea.paint if self.service.settings.illustrations else None,
        )
        self.drawer.changed.connect(self._sync_more)

        self.bubble = SpeechBubble(self)

        self._dismissed = self._live_keys()  # what already runs at startup does not pop up
        self.notifier = Notifier(self)
        self.shortcuts: list[QShortcut] = []
        self.tick_timer = QTimer(self)
        self.tick_timer.timeout.connect(self.on_tick)
        self.tick_timer.start(100)
        self.apply_settings()
        self.goto("home")
        self._geometry_restored = False
        self._on_top = False
        if service.settings.pinned:
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
            self._on_top = True

    def set_pinned(self, pinned: bool) -> None:
        self.service.settings.pinned = pinned
        self.service.save_settings()
        if self._on_top == pinned:
            return
        self._on_top = pinned
        if self.isVisible() and winapi_set_topmost(int(self.winId()), pinned):
            return  # in place: no hide and show (blink), the window keeps its size and position
        visible = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, pinned)
        if visible:
            self.show()

    # --- context for the pages -------------------------------------------------------------------------------
    def goto(self, key: str, sub: str | None = None) -> None:
        page = self.pages.get(key)
        if page is None:
            return
        self.drawer.close_drawer()
        self.stack.setCurrentWidget(page)
        current = key if key in self.nav else "more"
        for k, btn in self.nav.items():
            btn.setChecked(k == current)
        self._sync_more()
        if sub and hasattr(page, "set_mode"):
            page.set_mode(sub)  # type: ignore[attr-defined]
        page.on_show()  # type: ignore[attr-defined]
        page.update_live()  # type: ignore[attr-defined]

    def refresh_all(self) -> None:
        current = self.stack.currentWidget()
        if current is not None:
            current.on_show()  # type: ignore[attr-defined]
        for popup in self.popups.values():
            popup.update_live()

    def toast(self, text: str) -> None:
        """JellyTimer says it: a speech bubble beside the mascot, above the tab bar."""
        self.bubble.say(text, self.tabbar.geometry().top())

    def tray_message(self, title: str, text: str) -> None:
        if self.tray is not None:
            self.tray.message(title, text)

    def run_program(self, program_id: str) -> None:
        started = self.service.run_program(program_id)
        if isinstance(started, TimerItem):
            self.goto("timers")
        else:
            self.goto("pomodoro" if started.program.kind == "pomodoro" else "home")

    # --- drawer ("Plus") ---------------------------------------------------------------------------------------
    def _drawer_area(self) -> QRect:
        """Between the title bar and the tab bar, so "Plus" stays reachable (a second click closes the drawer)."""
        top = self._titlebar.geometry().bottom() + 1
        return QRect(0, top, self.width(), self.tabbar.geometry().top() - top - 2)

    def toggle_drawer(self) -> None:
        if self.drawer.is_open():
            self.drawer.close_drawer()
        else:
            self.drawer.open_drawer(self._drawer_area())

    def _sync_more(self) -> None:
        """The Plus button is fully lit when the page shown belongs to it. While its drawer is open over a tab of the
        bar it only takes the lit text, without the blue frame, so that two buttons are never framed at once."""
        current = self.stack.currentWidget()
        secondary = current is not None and getattr(current, "key", "") not in self.nav
        more = self.nav["more"]
        more.setChecked(self.drawer.is_open() or secondary)
        more.setProperty("ghost", more.isChecked() and not secondary)
        repolish(more)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.drawer.isVisible():
            self.drawer.fit(self._drawer_area())
        if self.bubble.isVisible():
            self.bubble.place(self.tabbar.geometry().top())

    # --- mini windows ----------------------------------------------------------------------------------------
    def _live_keys(self) -> set[str]:
        """What is running right now (a paused timer is not: resuming it may pop its mini window up again)."""
        s = self.service
        keys = {timer_key(t.id) for t in s.timers.active() if t.state == RUNNING}
        keys |= {run_key(r.id) for r in s.runs.values()}
        if s.stopwatch.state == SW_RUNNING:
            keys.add(STOPWATCH_KEY)
        return keys

    def show_popup(self, key: str) -> None:
        """Open the mini window of ``key`` on request (an assistant, a button): it may pop up by itself again later."""
        self._dismissed.discard(key)
        self.open_popup(key)

    def dismiss_popup(self, key: str) -> None:
        """Something that runs must not open its mini window by itself (it was started without one)."""
        self._dismissed.add(key)

    def open_popup(self, key: str) -> None:
        popup = self.popups.get(key)
        if popup is None:
            popup = self.popups[key] = RunPopup(self.service, key)
            popup.closed.connect(self._popup_closed)
            self._place(popup)
        popup.show()
        popup.raise_()

    def open_compact(self, source: str = "timer", timer_id: str | None = None) -> None:
        """Pages ask for the mini window of one thing: ``timer`` (+ id), ``stopwatch`` or ``run``."""
        if source == "stopwatch":
            self.open_popup(STOPWATCH_KEY)
        elif source == "run":
            run = next(iter(self.service.runs.values()), None)
            if run is not None:
                self.open_popup(run_key(run.id))
        else:
            timer = self.service.timers.items.get(timer_id or "") or self.service.selected_timer()
            if timer is not None:
                self.open_popup(timer_key(timer.id))

    def _place(self, popup: RunPopup) -> None:
        """Stack the mini windows down the right edge of the screen, each below the previous one."""
        # The screen the user is working on (cursor: the tray icon, or this window), not where the window was last left.
        screen = QGuiApplication.screenAt(QCursor.pos()) or self.screen() or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        others = sum(1 for p in self.popups.values() if p is not popup and area.contains(p.geometry().center()))
        x = area.right() - popup.width() - 16
        y = area.top() + 16 + others * (popup.height() + 10)
        popup.move(x, min(y, area.bottom() - popup.height() - 8))

    def _popup_closed(self, key: str) -> None:
        self.popups.pop(key, None)
        if key in self._live_keys():
            self._dismissed.add(key)  # closed by hand while still running: do not pop it up again

    def _sync_popups(self) -> None:
        live = self._live_keys()
        self._dismissed &= live
        for popup in list(self.popups.values()):
            if not popup.alive():
                popup.close()
        if self.service.settings.auto_popups:
            for key in sorted(live - self._dismissed - set(self.popups) - {STOPWATCH_KEY}):  # the stopwatch: by button
                self.open_popup(key)

    def toggle_compact(self) -> None:
        """Shortcut: hide the mini windows, or show one for everything that is running."""
        if any(p.isVisible() for p in self.popups.values()):
            for popup in list(self.popups.values()):
                popup.close()
            return
        keys = self.running_keys()
        for key in sorted(keys):
            self.open_popup(key)
        if not keys:
            self.toast(tr("Rien en cours."))

    def running_keys(self) -> set[str]:
        """Everything a mini window could show (running, paused or waiting)."""
        return self._live_keys() or self._every_key()

    def _every_key(self) -> set[str]:
        s = self.service
        keys = {timer_key(t.id) for t in s.timers.active()} | {run_key(r.id) for r in s.runs.values()}
        if s.stopwatch.state != SW_IDLE:
            keys.add(STOPWATCH_KEY)
        return keys

    def show_main(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    # --- settings, shortcuts ---------------------------------------------------------------------------------
    def apply_settings(self) -> None:
        s = self.service.settings
        for shortcut in self.shortcuts:
            shortcut.setEnabled(False)
            shortcut.deleteLater()
        self.shortcuts = []
        for action, entry in s.shortcuts.items():
            if action in SHORTCUT_ACTIONS and entry.key:
                seq = QKeySequence(entry.key)
                if seq.isEmpty():
                    continue
                sc = QShortcut(seq, self)
                sc.setContext(Qt.ShortcutContext.ApplicationShortcut)
                sc.activated.connect(lambda a=action: self.run_action(a))
                self.shortcuts.append(sc)
        if self.hotkeys is not None:
            self.hotkey_problems = self.hotkeys.apply(s.shortcuts)
        for popup in self.popups.values():
            popup.apply_settings()
        self.update()

    def run_action(self, action: str) -> None:
        """Shortcut or global hotkey: the service handles what it can, the window the rest."""
        if self.service.perform(action):
            return
        if action == "open_app":
            self.show_main()
        elif action == "toggle_compact":
            self.toggle_compact()

    # --- tick ------------------------------------------------------------------------------------------------
    def on_tick(self) -> None:
        self.service.tick()
        self.sea.refresh()  # the animations setting may have changed
        visible = self.isVisible() and not self.isMinimized()
        self._sync_popups()
        popups_visible = any(p.isVisible() for p in self.popups.values())
        self.tick_timer.setInterval(100 if visible or popups_visible else 250)
        if visible:
            page = self.stack.currentWidget()
            page.update_live()  # type: ignore[attr-defined]
        for popup in self.popups.values():
            popup.update_live()
        if self.tray is not None and (self.tray.icon.isVisible()):
            self.tray.update_tooltip()

    # --- window life -----------------------------------------------------------------------------------------
    def paintEvent(self, _event) -> None:  # noqa: N802
        paint_window(self, self.service.settings.illustrations, self.sea.paint)

    def showEvent(self, event) -> None:  # noqa: N802
        if not self._geometry_restored:
            self._geometry_restored = True
            g = self.service.settings.window_geometry
            if len(g) == 4 and g[2] >= self.MIN_SIZE[0] and g[3] >= self.MIN_SIZE[1]:
                rect = QRect(*g)
                if rect.width() > rect.height():  # a wide frame saved by the old layout: keep the portrait default
                    rect.setSize(self.size())
                if any(screen.availableGeometry().intersects(rect) for screen in QGuiApplication.screens()):
                    self.setGeometry(rect)
        super().showEvent(event)

    def changeEvent(self, event) -> None:  # noqa: N802
        if (
            event.type() == QEvent.Type.WindowStateChange
            and self.isMinimized()
            and self.service.settings.minimize_to_tray
            and self.tray_available
        ):
            QTimer.singleShot(0, self.hide)
        super().changeEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        s = self.service.settings
        if self.quitting:  # the state was already written by quit()
            event.accept()
            return
        self._remember_geometry()
        if s.close_to_tray and self.tray_available:
            event.ignore()
            self.hide()
            if not s.tray_hint_shown:
                s.tray_hint_shown = True
                self.service.save_settings()
                self.tray_message(
                    "JellyTimer", tr("JellyTimer continue en arrière-plan. Clic droit sur l'icône pour quitter.")
                )
            return
        event.ignore()
        self.quit()

    def _remember_geometry(self) -> None:
        if not self.isMaximized() and not self.isMinimized():
            r = self.geometry()
            self.service.settings.window_geometry = [r.x(), r.y(), r.width(), r.height()]
            self.service.save_settings()

    def quit(self) -> None:
        """Real exit. Asks first when something would stop working (timers, alarms, ringing)."""
        if self.service.has_pending_work() and not ask(
            self,
            tr("Quitter JellyTimer"),
            tr(
                "Des minuteurs, sessions ou alarmes sont actifs : ils ne sonneront plus tant que JellyTimer est fermé. Quitter quand même ?"
            ),
            tr("Quitter"),
            tr("Rester"),
            danger=True,
        ):
            return
        self._remember_geometry()
        self.quitting = True
        self.tick_timer.stop()
        if self.tray is not None:
            self.tray.hide()
        for window in list(self.notifier.windows.values()):
            window.close()
        for popup in list(self.popups.values()):
            popup.close()
        self.service.shutdown()
        self.close()
        QApplication.quit()
