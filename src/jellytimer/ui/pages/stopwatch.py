"""Stopwatch page: precise elapsed time, laps, clipboard and CSV export."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import QAbstractItemView, QFileDialog, QHeaderView, QTableWidget, QTableWidgetItem

from ...core.formatting import format_stopwatch
from ...core.stopwatch import IDLE, RUNNING
from ..theme import SUCCESS, WARNING, tr
from ..widgets import DigitLabel, Panel, button, flow, inform, label
from .base import Page


class StopwatchPage(Page):
    key = "stopwatch"

    def __init__(self, ctx) -> None:
        super().__init__(
            ctx,
            tr("Chronomètre"),
            tr("Mesure basée sur l'horloge monotone haute résolution ; l'affichage n'influence pas la mesure."),
        )
        s = self.service
        panel = Panel()
        self.digits = DigitLabel("00:00.00", 80)
        self.main = button("", "action", lambda: s.stopwatch_action("toggle"))
        self.main.setMinimumWidth(110)
        self.lap = button(tr("Tour"), "primary", lambda: s.stopwatch_action("lap"), tip=tr("Enregistrer un tour"))
        self.stop = button(
            tr("Arrêter"),
            "stop",
            slot=lambda: s.stopwatch_action("stop"),
            tip=tr("Arrêter et enregistrer dans l'historique"),
        )
        self.reset = button(tr("Réinitialiser"), slot=lambda: s.stopwatch_action("reset"))
        self.compact = button(
            "", slot=lambda: ctx.open_compact("stopwatch"), tip=tr("Ouvrir dans une mini-fenêtre"), icon="external"
        )
        panel.add(self.digits)
        self.compact.setFixedWidth(44)
        panel.add(flow(self.main, self.lap, self.stop, self.reset, self.compact))
        self.col.addWidget(panel)

        laps = Panel(tr("Tours"))
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([tr("N°"), tr("Tour"), tr("Cumulé")])
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setMinimumHeight(160)
        laps.add(self.table)
        laps.add(flow(button(tr("Supprimer le tour"), slot=self._delete_lap),
                      button(tr("Copier"), slot=self._copy),
                      button(tr("Exporter en CSV…"), slot=self._export)))  # fmt: skip
        self.legend = label("", muted=True)
        laps.add(self.legend)
        self.col.addWidget(laps)
        self.finish()
        self._shown_laps: tuple = ()

    def _precision(self) -> str:
        return self.service.settings.stopwatch_precision

    def _delete_lap(self) -> None:
        current = self.table.currentRow()
        if current >= 0:
            if (item := self.table.item(current, 0)) is not None:
                self.service.stopwatch.delete_lap(int(item.text()))

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self.service.stopwatch.to_text(self._precision()))
        self.ctx.toast(tr("Résultats copiés dans le presse-papiers."))

    def _export(self) -> None:
        name, _ = QFileDialog.getSaveFileName(self, tr("Exporter les tours"), "chronometre.csv", "CSV (*.csv)")
        if name:
            try:
                Path(name).write_text(
                    self.service.stopwatch.to_csv(self._precision()), encoding="utf-8-sig", newline=""
                )
            except OSError as exc:
                inform(self, tr("Export impossible"), str(exc), warning=True)

    def on_show(self) -> None:
        self._shown_laps = ()
        self.update_live()

    def update_live(self) -> None:
        sw = self.service.stopwatch
        precision = self._precision()
        self.digits.set_text(format_stopwatch(sw.elapsed_ms(), precision))
        self.main.setText({IDLE: tr("Démarrer"), RUNNING: tr("Pause")}.get(sw.state, tr("Reprendre")))
        self.lap.setEnabled(sw.state == RUNNING)
        self.stop.setEnabled(sw.state != IDLE)
        self.reset.setEnabled(sw.state != IDLE or bool(sw.laps))
        key = (tuple((lp.index, lp.lap_ms) for lp in sw.laps), precision)
        if key == self._shown_laps:
            return
        self._shown_laps = key
        best, worst = sw.best_worst()
        self.table.setRowCount(len(sw.laps))
        for r, lap in enumerate(reversed(sw.laps)):  # most recent first
            texts = (str(lap.index), format_stopwatch(lap.lap_ms, precision), format_stopwatch(lap.total_ms, precision))
            for c, text in enumerate(texts):
                item = QTableWidgetItem(text)
                if lap.index == best:
                    item.setForeground(QColor(SUCCESS))
                elif lap.index == worst:
                    item.setForeground(QColor(WARNING))
                self.table.setItem(r, c, item)
        self.legend.setText(tr("Vert : meilleur tour — Orange : tour le plus long.") if best else "")
