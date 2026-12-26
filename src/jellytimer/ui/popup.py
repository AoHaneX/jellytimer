"""Mini window for one timer, the stopwatch or one program run: big digits, pause, stop, reset. Nothing else."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from ..core import programs as run_state
from ..core.countdown import FINISHED, IDLE, PAUSED
from ..core.formatting import format_hms, format_stopwatch
from ..core.stopwatch import IDLE as SW_IDLE
from ..core.stopwatch import RUNNING as SW_RUNNING
from ..platform.winapi import set_topmost
from .theme import WARNING, app_icon, paint_cover, paint_window, tokens, tr
from .widgets import DigitLabel, SmallProgress, button, label, row, set_icon, show_child, tool_button

SIZE = (260, 196)  # width, height in pixels: the "small rectangle" of the brief

# The timer's drop-down (arrow): fixed adjustments, plus one more that adds the timer's own duration in whole minutes.
# Removing more than what is left rings the timer at once.
ADJUSTMENTS = (("−5 min", -300), ("−1 min", -60), ("+1 min", 60), ("+5 min", 300), ("+10 min", 600))
CHIP_HEIGHT = 28
ADJUST_EXTRA = 2 * CHIP_HEIGHT + 8  # two rows of chips, the gap between them and the gap above (window grows by this)
ARROW_ROW = 24  # a timer's window is this much taller: the arrow sits in a row of its own under Pause and Stop


def timer_key(timer_id: str) -> str:
    return f"t:{timer_id}"


def run_key(run_id: str) -> str:
    return f"r:{run_id}"


STOPWATCH_KEY = "sw"


class RunPopup(QWidget):
    """``key`` is ``t:<id>`` (timer), ``sw`` (stopwatch) or ``r:<id>`` (program run)."""

    closed = Signal(str)

    def __init__(self, service, key: str) -> None:
        super().__init__()
        self.service, self.key = service, key
        self._unit_min = 0  # the timer's own duration in whole minutes: what "+X min" adds
        self._height = SIZE[1] + (ARROW_ROW if key.startswith("t:") else 0)
        self.setWindowTitle("JellyTimer")
        self.setWindowIcon(app_icon())
        self._on_top = service.settings.compact_on_top
        flags = Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
        self.setWindowFlags(flags | Qt.WindowType.WindowStaysOnTopHint if self._on_top else flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(SIZE[0], self._height)

        self.name = label("", muted=True, wrap=False)
        self.name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        header = _Header()
        top = QHBoxLayout(header)
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(self.name, 1)
        self.pin = tool_button("pin", tr("Garder au premier plan"), checkable=True)
        self.pin.setChecked(self._on_top)
        self.pin.toggled.connect(self._pinned)
        top.addWidget(self.pin)
        top.addWidget(tool_button("close", tr("Fermer cette mini-fenêtre"), self.close))
        self.digits = DigitLabel("00:00", 64, fit=True)
        self.progress = SmallProgress()
        self.percent = label("", wrap=False)  # how much of the countdown has gone by, tiny and pale, above the bar
        self.percent.setStyleSheet("color: rgba(235, 243, 255, 170); font-size: 11px;")
        self.percent.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.main = button("", "action", self._main)
        self.stop = button(tr("Arrêter"), "stop", self._stop, tip=tr("Arrêter et fermer"))
        self.reset = button(tr("Réinitialiser"), "flat", self._reset)
        self.lap = button(tr("Tour"), "flat", lambda: self.service.stopwatch_action("lap"))
        show_child(self.lap, key == STOPWATCH_KEY)
        self.more = button("", "flat", self._toggle_adjust, icon="down")  # timers only: the drop-down of adjustments
        self.more.setFixedSize(44, 20)
        show_child(self.more, key.startswith("t:"))
        self.adjust = QWidget()
        grid = QGridLayout(self.adjust)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)
        self.unit_chip = button("", "chip", self._add_unit)
        self._chips = [(s, button(text, "chip", lambda _=False, s=s: self._add(s))) for text, s in ADJUSTMENTS]
        for _seconds, chip in [*self._chips, (0, self.unit_chip)]:
            chip.setParent(self.adjust)  # owned by the panel even while out of the grid
            chip.setFixedHeight(CHIP_HEIGHT)
        self._grid = grid
        self._arranged: tuple[int, ...] | None = None
        for column in range(3):
            grid.setColumnStretch(column, 1)
        show_child(self.adjust, False)
        self._toggle_adjust(show=False)
        show_child(self.progress, key != STOPWATCH_KEY)
        show_child(self.percent, key != STOPWATCH_KEY)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 8, 10, 8)
        layout.setSpacing(4)
        layout.addWidget(header)
        layout.addWidget(self.digits, 1)
        layout.addWidget(self.percent)
        layout.addWidget(self.progress)
        layout.addLayout(row(self.main, self.stop, spacing=8))
        layout.addLayout(row(None, self.more, None))  # centred, right under Pause and Stop
        layout.addWidget(self.adjust)  # opens here, so Reset stays under every adjustment
        layout.addLayout(row(None, self.reset, self.lap, None, spacing=4))
        self.update_live()

    # --- target ---------------------------------------------------------------------------------------------
    def _timer(self):
        return self.service.timers.items.get(self.key[2:]) if self.key.startswith("t:") else None

    def _run(self):
        return self.service.runs.get(self.key[2:]) if self.key.startswith("r:") else None

    def alive(self) -> bool:
        """False once the target is gone or finished (a finished timer is handled by the ring window)."""
        if self.key == STOPWATCH_KEY:
            return True
        if (t := self._timer()) is not None:
            return t.state != FINISHED
        return self._run() is not None

    # --- window ---------------------------------------------------------------------------------------------
    def apply_settings(self) -> None:
        self.pin.setChecked(self.service.settings.compact_on_top)

    def _pinned(self, on: bool) -> None:
        """The pin keeps this window above the others; the choice is remembered for the next mini windows."""
        self.service.settings.compact_on_top = on
        self.service.save_settings()
        if self._on_top == on:
            return
        self._on_top = on
        if self.isVisible() and set_topmost(int(self.winId()), on):
            return  # in place: no hide and show (blink)
        visible = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on)
        if visible:
            self.show()

    def paintEvent(self, _event) -> None:  # noqa: N802
        paint_window(
            self,
            self.service.settings.illustrations,
            lambda p, w, h: paint_cover(p, "mini-fenetre.webp", w, h, 140, self._height),
        )

    def mousePressEvent(self, event) -> None:  # noqa: N802
        handle = self.windowHandle()
        if event.button() == Qt.MouseButton.LeftButton and handle is not None:
            handle.startSystemMove()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.closed.emit(self.key)
        event.accept()

    # --- controls -------------------------------------------------------------------------------------------
    def _main(self) -> None:
        s = self.service
        if self.key == STOPWATCH_KEY:
            s.stopwatch_action("toggle")
        elif (t := self._timer()) is not None:
            s.timer_action(t.id, "toggle")
        elif (r := self._run()) is not None:
            s.run_action(r.id, "continue" if r.state == run_state.WAITING else "toggle")
        self.update_live()

    def _stop(self) -> None:
        s = self.service
        if self.key == STOPWATCH_KEY:
            s.stopwatch_action("stop")
        elif (t := self._timer()) is not None:
            s.timer_action(t.id, "stop")
        elif (r := self._run()) is not None:
            s.run_action(r.id, "cancel")
        self.close()

    def _reset(self) -> None:
        s = self.service
        if self.key == STOPWATCH_KEY:
            s.stopwatch_action("reset")
        elif (t := self._timer()) is not None:
            s.timer_action(t.id, "restart")
        elif (r := self._run()) is not None:
            s.run_action(r.id, "skip")  # a run has no "restart": the small button moves on to the next phase
        self.update_live()

    def _toggle_adjust(self, show: bool | None = None) -> None:
        show = self.adjust.isHidden() if show is None else show
        if show:
            self.digits.setFixedHeight(self.digits.height())  # the digits keep their size: only the window grows
        else:
            self.digits.setMinimumHeight(0)
            self.digits.setMaximumHeight(16_777_215)
        show_child(self.adjust, show)
        set_icon(self.more, "up" if show else "down")
        self.more.setIconSize(QSize(14, 14))
        self.more.setToolTip(tr("Masquer les ajustements") if show else tr("Ajuster le temps restant"))
        self.more.setAccessibleName(self.more.toolTip())
        self.setFixedSize(SIZE[0], self._height + (ADJUST_EXTRA if show else 0))

    def _arrange_chips(self, unit_min: int) -> None:
        """The chips in order of time, the "+X min" of the timer's own length among them (0: it is not shown)."""
        if self._arranged == (unit_min,):
            return
        self._arranged = (unit_min,)
        chips = [*self._chips, (unit_min * 60, self.unit_chip)] if unit_min else self._chips
        for _seconds, chip in [*self._chips, (0, self.unit_chip)]:
            self._grid.removeWidget(chip)
        for index, (_seconds, chip) in enumerate(sorted(chips, key=lambda pair: pair[0])):
            self._grid.addWidget(chip, index // 3, index % 3)

    def _add(self, seconds: int) -> None:
        if (t := self._timer()) is not None:
            self.service.timer_action(t.id, "add", seconds)
            self.update_live()

    def _add_unit(self) -> None:
        self._add((self._unit_min or 0) * 60)

    def _show_progress(self, fraction: float) -> None:
        self.progress.set_fraction(fraction)
        self.percent.setText(f"{int(max(0.0, min(1.0, fraction)) * 100)} %")  # rounded down: 100 % only when it is over

    # --- display --------------------------------------------------------------------------------------------
    def update_live(self) -> None:
        s = self.service
        self.digits.set_color(tokens("text.primary"))
        if self.key == STOPWATCH_KEY:
            sw = s.stopwatch
            self.name.setText(tr("Chronomètre") + (f" — {len(sw.laps)} " + tr("tour(s)") if sw.laps else ""))
            self.digits.set_text(format_stopwatch(sw.elapsed_ms(), s.settings.stopwatch_precision))
            self.main.setText({SW_IDLE: tr("Démarrer"), SW_RUNNING: tr("Pause")}.get(sw.state, tr("Reprendre")))
            self.lap.setEnabled(sw.state == SW_RUNNING)
            self.stop.setEnabled(sw.state != SW_IDLE)
        elif (t := self._timer()) is not None:
            self.name.setText(t.name)
            self.digits.set_text(format_hms(s.timers.remaining_ms(t.id)))
            self._show_progress(t.countdown.progress(s.clock) if t.state != IDLE else 0)
            self.main.setText({IDLE: tr("Démarrer"), PAUSED: tr("Reprendre")}.get(t.state, tr("Pause")))
            self.stop.setEnabled(t.state != IDLE)
            self._unit_min = t.countdown.base_ms // 60_000
            fixed = {
                seconds // 60 for _text, seconds in ADJUSTMENTS if seconds > 0
            }  # no second "+10 min" on a 10 min timer
            self.unit_chip.setText(f"+{self._unit_min} min")
            self.unit_chip.setToolTip(tr("Ajouter la durée du minuteur"))
            show_child(self.unit_chip, self._unit_min >= 1 and self._unit_min not in fixed)
            self._arrange_chips(self._unit_min if not self.unit_chip.isHidden() else 0)
            if t.state == FINISHED:
                self.digits.set_color(WARNING)
        elif (r := self._run()) is not None:
            waiting = r.state == run_state.WAITING
            self.name.setText(f"{r.program.name} — {r.phase.label}")
            self.digits.set_text(format_hms(r.phase.seconds * 1000 if waiting else r.countdown.remaining_ms(s.clock)))
            self._show_progress(0 if waiting else r.countdown.progress(s.clock))
            self.main.setText(
                tr("Continuer") if waiting else (tr("Reprendre") if r.state == run_state.PAUSED else tr("Pause"))
            )
            self.reset.setText(tr("Terminer") if r.on_last_phase else tr("Phase suivante"))


class _Header(QWidget):
    """Same look as the main title bar (round, transparent icon buttons)."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("titlebar")
