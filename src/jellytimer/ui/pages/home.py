"""Home: identity, active sessions, next alarm, favourites, quick actions, recent activity."""

from __future__ import annotations

from datetime import timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QSpinBox, QVBoxLayout

from ...core import programs as run_state
from ...core.countdown import PAUSED
from ...core.formatting import format_duration, format_hms, format_when
from ...core.stats import daily_focus_seconds
from ...models.history import KIND_LABELS, STATUS_LABELS
from ..theme import style_title, tr
from ..widgets import MascotLabel, Panel, SmallProgress, button, flow, label, row, show_child
from .base import KeyedRows, Page, clear_layout


class HomePage(Page):
    key = "home"

    def __init__(self, ctx) -> None:
        super().__init__(ctx, "", "")
        banner = Panel()
        self.mascot = MascotLabel("mascot-home.png", 84, ctx.service.settings.animations)
        show_child(self.mascot, ctx.service.settings.illustrations)
        name = label("JellyTimer")
        style_title(name, 34)
        tagline = label(tr("Minuteurs, alarmes et sessions personnalisées — 100 % local."), muted=True)
        text = QVBoxLayout()
        text.addStretch(1)
        text.addWidget(name)
        text.addWidget(tagline)
        text.addStretch(1)
        layout = row(self.mascot, 12)
        layout.addLayout(text, 1)
        banner.add(layout)
        self.col.addWidget(banner)

        quick = Panel(tr("Actions rapides"))
        self.minutes = QSpinBox()
        self.minutes.setRange(1, 600)
        self.minutes.setValue(10)
        self.minutes.setSuffix(" min")
        quick.add(flow(
            self.minutes, button(tr("Démarrer un minuteur"), "action", self._start_timer),
            button(tr("Chronomètre"), "primary", self._start_stopwatch),
            button(tr("Sieste"), slot=lambda: ctx.goto("nap")),
            button(tr("Pomodoro"), slot=self._start_pomodoro)))  # fmt: skip
        self.col.addWidget(quick)

        left, right = self.col, self.col  # a single column: the window is phone-sized
        self.active = Panel(tr("En cours"))
        self.active_empty = label(tr("Rien en cours."), muted=True)
        self.active.add(self.active_empty)
        self.active_list = QVBoxLayout()
        self.active.body.addLayout(self.active_list)
        self.active_rows = KeyedRows(self.active_list, self._make_active)
        self.next = Panel(tr("Prochaine alarme"))
        self.next_label = label("", wrap=True)
        self.next.add(self.next_label)
        left.addWidget(self.active)
        left.addWidget(self.next)
        self.favorites = Panel(tr("Programmes favoris"))
        self.fav_layout = QVBoxLayout()
        self.favorites.body.addLayout(self.fav_layout)
        self.recent = Panel(tr("Activité récente"))
        self.recent_layout = QVBoxLayout()
        self.recent.body.addLayout(self.recent_layout)
        right.addWidget(self.favorites)
        right.addWidget(self.recent)
        self.finish()
        self._static_key: tuple | None = None

    # --- quick actions --------------------------------------------------------------------------------------
    def _start_timer(self) -> None:
        minutes = self.minutes.value()
        self.service.create_timer(tr("Minuteur {m} min").format(m=minutes), minutes * 60)
        self.ctx.goto("timers")

    def _start_stopwatch(self) -> None:
        self.service.stopwatch_action("start")
        self.ctx.goto("stopwatch")

    def _start_pomodoro(self) -> None:
        profiles = [p for p in self.service.programs if p.kind == "pomodoro"]
        if profiles and not any(r.program.kind == "pomodoro" for r in self.service.runs.values()):
            self.service.run_program(profiles[0].id)
        self.ctx.goto("pomodoro")

    # --- live lists -----------------------------------------------------------------------------------------
    def _make_active(self, key, data):
        frame = QFrame()
        name, time_label, bar = label(""), label("", role="accent"), SmallProgress()
        box = QVBoxLayout(frame)
        box.setContentsMargins(0, 2, 0, 2)
        box.setSpacing(2)
        box.addLayout(row(name, None, time_label))
        box.addWidget(bar)
        frame.setCursor(Qt.CursorShape.PointingHandCursor)
        frame.mousePressEvent = lambda _e, k=key: self.ctx.goto(  # type: ignore[method-assign, misc]
            "timers" if k.startswith("t:") else ("pomodoro" if k.startswith("p:") else "nap")
        )

        def update(item) -> None:
            title, remaining, fraction, paused = item
            name.setText(title + (tr(" (en pause)") if paused else ""))
            time_label.setText(remaining)
            bar.set_fraction(fraction)

        return frame, update

    def on_show(self) -> None:
        self.mascot.setVisible(self.service.settings.illustrations)
        self.mascot.set_animated(self.service.settings.animations and self.service.settings.illustrations)
        self._static_key = None
        self.update_live()

    def update_live(self) -> None:
        s = self.service
        items: list[tuple[str, tuple]] = []
        for t in s.timers.active():
            items.append((f"t:{t.id}", (t.name, format_hms(s.timers.remaining_ms(t.id)), t.countdown.progress(s.clock),
                                        t.state == PAUSED)))  # fmt: skip
        for r in s.runs.values():
            waiting = r.state == run_state.WAITING
            remaining = r.phase.seconds * 1000 if waiting else r.countdown.remaining_ms(s.clock)
            kind = "p" if r.program.kind == "pomodoro" else "r"
            items.append((f"{kind}:{r.id}", (f"{r.program.name} — {r.phase.label}", format_hms(remaining),
                                             0 if waiting else r.countdown.progress(s.clock), r.state == run_state.PAUSED)))  # fmt: skip
        self.active_empty.setVisible(not items)
        self.active_rows.sync(items)

        upcoming = s.upcoming_alarms(1)
        if upcoming:
            when, alarm = upcoming[0]
            self.next_label.setText(f"{alarm.name} — {alarm.time}\n{format_when(when, s.clock.now())}")
        else:
            self.next_label.setText(tr("Aucune alarme programmée."))

        # Static lists change rarely: rebuild them only when their content changes.
        favorites = [(p.id, p.name, p.color, p.total_seconds) for p in s.favorites()]
        history = s.history(limit=5)
        today = daily_focus_seconds(s.history(since=s.clock.now() - timedelta(days=1), limit=500), s.clock.now().date())
        key = (tuple(favorites), tuple((e.id, e.status) for e in history), today)
        if key == self._static_key:
            return
        self._static_key = key
        clear_layout(self.fav_layout)
        if not favorites:
            self.fav_layout.addWidget(
                label(tr("Marquez un programme en favori (★) pour le lancer d'ici."), muted=True, wrap=True)
            )
        for program_id, name, color, seconds in favorites:
            b = button(f"{name}  ·  {format_duration(seconds)}", slot=lambda i=program_id: self._run(i))
            b.setStyleSheet(f"QPushButton {{ border-left: 6px solid {color}; text-align: left; }}")
            self.fav_layout.addWidget(b)
        clear_layout(self.recent_layout)
        if today:
            self.recent_layout.addWidget(
                label(tr("Concentration aujourd'hui : {d}").format(d=format_duration(today)), role="accent")
            )
        if not history:
            self.recent_layout.addWidget(label(tr("Pas encore d'activité."), muted=True))
        for e in history:
            self.recent_layout.addWidget(
                label(
                    f"{e.started_at:%d/%m %H:%M} · {tr(KIND_LABELS.get(e.kind, e.kind))} · {e.name} · "
                    f"{format_duration(e.actual_s)} · {tr(STATUS_LABELS.get(e.status, e.status))}",
                    muted=True,
                )
            )

    def _run(self, program_id: str) -> None:
        self.ctx.run_program(program_id)
