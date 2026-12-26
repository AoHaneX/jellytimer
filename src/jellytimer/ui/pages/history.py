"""History and light statistics."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import cast

from PySide6.QtCore import QDate, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDateEdit,
    QFileDialog,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...core.formatting import format_duration
from ...core.stats import completed_sessions, daily_focus_seconds, focus_by_program, weekly_focus_seconds
from ...models.history import KIND_LABELS, STATUS_LABELS, HistoryEntry
from ...services.app_service import history_to_csv
from ..theme import DANGER, SUCCESS, WARNING, tokens, tr
from ..widgets import Panel, ResponsiveTable, SmallProgress, WrapCheck, ask, button, flow, inform, label, row
from .base import Page, clear_layout

_COLUMNS_KEY = "history_columns"  # widths of the resizable columns, kept on this computer
_DEFAULT_WIDTHS = [110, 110, 110, 95, 190]  # name, type, length, state, goal; the date takes the rest
_STATUS_COLORS = {"completed": SUCCESS, "interrupted": WARNING, "cancelled": DANGER}


def _tile(caption: str) -> tuple[QWidget, QLabel]:
    """A big figure with its caption underneath."""
    box, value = QWidget(), label("", role="stat", wrap=True)
    column = QVBoxLayout(box)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(0)
    column.addWidget(value)
    column.addWidget(label(caption, muted=True))
    return box, value


def _when(started: datetime, now: datetime) -> str:
    """``25/12 · 14:30``; the year only appears for an older entry."""
    return started.strftime("%d/%m · %H:%M" if started.year == now.year else "%d/%m/%Y · %H:%M")


def _length(entry: HistoryEntry) -> str:
    """What really ran, and what was planned when it stopped short."""
    if not entry.actual_s and not entry.planned_s:
        return "—"
    actual = format_duration(entry.actual_s)
    return (
        actual
        if not entry.planned_s or entry.planned_s == entry.actual_s
        else f"{actual} / {format_duration(entry.planned_s)}"
    )


class HistoryPage(Page):
    key = "history"

    def __init__(self, ctx) -> None:
        super().__init__(ctx, tr("Historique"), tr("Stocké uniquement sur cet ordinateur."))
        self.stats = Panel(tr("Temps de concentration"))
        today, self.today_value = _tile(tr("Aujourd'hui"))
        week, self.week_value = _tile(tr("Sur 7 jours"))
        sessions, self.sessions_value = _tile(tr("Séances terminées"))
        self.bars = QVBoxLayout()
        self.stats.add(
            label(
                tr("Seul le temps des phases de concentration (Pomodoro, programmes) compte, pas les pauses."),
                muted=True,
            )
        )
        self.stats.add(row(today, week, sessions, spacing=16))
        self.stats.add(self.bars)
        self.col.addWidget(self.stats)

        filters = Panel()
        self.kind = QComboBox()
        self.kind.addItem(tr("Tous les types"), "")
        for key, text in KIND_LABELS.items():
            self.kind.addItem(tr(text), key)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Rechercher par nom"))
        self.by_date = WrapCheck(tr("Entre le"))
        self.since = QDateEdit(QDate.currentDate().addDays(-30))
        self.until = QDateEdit(QDate.currentDate())
        for edit in (self.since, self.until):
            edit.setCalendarPopup(True)
            edit.setDisplayFormat("dd/MM/yy")
        self.search.setMinimumWidth(1)
        filters.add(row(self.kind, self.search))
        filters.add(row(self.by_date, self.since, label(tr("et le"), muted=True, wrap=False), self.until))
        self.col.addWidget(filters)

        self.table = ResponsiveTable(0, 6, (1, 4))
        self.table.setHorizontalHeaderLabels(
            [tr("Nom"), tr("Type"), tr("Durée"), tr("État"), tr("Objectif"), tr("Date")]
        )
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)  # the user drags the borders
        header.setStretchLastSection(True)  # the date, which is the least needed, takes what is left
        header.setMinimumSectionSize(50)
        for column, width in enumerate(self._saved_widths()):
            self.table.setColumnWidth(column, width)
        self._widths_timer = QTimer(self, singleShot=True, interval=400)  # one write per drag, not one per pixel
        self._widths_timer.timeout.connect(self._save_widths)
        header.sectionResized.connect(lambda *_: self._widths_timer.start())
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setMinimumHeight(320)
        self.col.addWidget(self.table)
        self.col.addLayout(flow(button(tr("Supprimer la sélection"), slot=self._delete_selected),
                                button(tr("Tout effacer…"), "danger", self._clear),
                                button(tr("Exporter en CSV…"), slot=self._export)))  # fmt: skip
        self.finish()
        self.entries: list[HistoryEntry] = []
        self._last_id: int | None = None
        for signal in (
            self.kind.currentIndexChanged,
            self.search.textChanged,
            self.by_date.toggled,
            self.since.dateChanged,
            self.until.dateChanged,
        ):
            signal.connect(self.reload)

    def _saved_widths(self) -> list[int]:
        saved = self.service.db.kv_get(_COLUMNS_KEY)
        ok = isinstance(saved, list) and len(saved) == len(_DEFAULT_WIDTHS)
        if ok and all(isinstance(w, int) and not isinstance(w, bool) and 50 <= w <= 2000 for w in saved):
            return saved
        return list(_DEFAULT_WIDTHS)

    def _save_widths(self) -> None:
        widths = self._saved_widths()
        for column, old in enumerate(widths):
            if not self.table.isColumnHidden(
                column
            ):  # a hidden column (phone-sized window) reads 0: keep its old width
                widths[column] = max(50, self.table.columnWidth(column)) if self.table.columnWidth(column) else old
        self.service.db.kv_set(_COLUMNS_KEY, widths)

    def _filters(self) -> dict:
        args: dict = {"limit": 3000}
        if self.kind.currentData():
            args["kind"] = self.kind.currentData()
        if self.search.text().strip():
            args["text"] = self.search.text().strip()
        if self.by_date.isChecked():
            args["since"] = datetime.combine(cast(date, self.since.date().toPython()), time.min)
            args["until"] = datetime.combine(cast(date, self.until.date().toPython()), time.max)
        return args

    def on_show(self) -> None:
        self.reload()

    def reload(self) -> None:
        self.entries = self.service.history(**self._filters())
        self.table.setRowCount(len(self.entries))
        now = self.service.clock.now()
        for r, e in enumerate(self.entries):
            cells = (e.name, tr(KIND_LABELS.get(e.kind, e.kind)), _length(e), tr(STATUS_LABELS.get(e.status, e.status)),
                     e.goal, _when(e.started_at, now))  # fmt: skip
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if c == 3:
                    item.setForeground(QColor(_STATUS_COLORS.get(e.status, tokens("text.secondary"))))
                elif c in (1, 5):
                    item.setForeground(QColor(tokens("text.secondary")))
                self.table.setItem(r, c, item)
        latest = self.service.db.history_query(limit=1)  # the newest of all, whatever the filters hide
        self._last_id = latest[0].id if latest else None
        self._stats()

    def _stats(self) -> None:
        now = self.service.clock.now()
        recent = self.service.history(since=now - timedelta(days=90), limit=20000)
        today = now.date()
        self.today_value.setText(format_duration(daily_focus_seconds(recent, today)))
        self.week_value.setText(format_duration(weekly_focus_seconds(recent, today)))
        self.sessions_value.setText(str(completed_sessions(recent)))
        clear_layout(self.bars)
        by_program = focus_by_program(recent)[:5]
        top = by_program[0][1] if by_program else 1
        for name, seconds in by_program:
            bar = SmallProgress()
            bar.set_fraction(seconds / top)
            self.bars.addLayout(row(label(name), None, label(format_duration(seconds), muted=True, wrap=False)))
            self.bars.addWidget(bar)
        if by_program:
            self.bars.insertWidget(0, label(tr("Par programme, sur 90 jours"), muted=True))

    def _delete_selected(self) -> None:
        ids = [self.entries[i.row()].id for i in self.table.selectionModel().selectedRows()]
        if ids and ask(self, tr("Supprimer"), tr("Supprimer {n} entrée(s) ?").format(n=len(ids)), tr("Supprimer")):
            self.service.db.history_delete([i for i in ids if i is not None])
            self.reload()

    def _clear(self) -> None:
        if ask(
            self, tr("Tout effacer"), tr("Effacer tout l'historique ? Cette action est définitive."), tr("Tout effacer")
        ):
            self.service.db.history_clear()
            self.reload()

    def _export(self) -> None:
        name, _ = QFileDialog.getSaveFileName(
            self, tr("Exporter l'historique"), "historique-jellytimer.csv", "CSV (*.csv)"
        )
        if name:
            try:
                Path(name).write_text(history_to_csv(self.entries), encoding="utf-8-sig", newline="")
            except OSError as exc:
                inform(self, tr("Export impossible"), str(exc), warning=True)

    def update_live(self) -> None:
        latest = self.service.db.history_query(limit=1)
        latest_id = latest[0].id if latest else None
        if latest_id != self._last_id and not self.by_date.isChecked() and not self.search.text():
            self.reload()
