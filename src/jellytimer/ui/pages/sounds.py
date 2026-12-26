"""Sound library: a plain list (play, name, length). Double-click a sound to edit it in its own window."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QMenu,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from ...core.formatting import format_duration
from ...core.waveform import duration_ms
from ...models.sound import AUDIO_EXTENSIONS, Sound
from ...platform.mci import AudioError
from ...services.audio import ResolvedSound
from ..sound_dialog import PREVIEW_KEY, SoundDialog, clock, confirm_delete
from ..theme import tr
from ..widgets import button, flow, inform, label, set_icon
from .base import Page

__all__ = ["PREVIEW_KEY", "SoundsPage", "clock"]


class SoundsPage(Page):
    key = "sounds"

    def __init__(self, ctx) -> None:
        super().__init__(
            ctx,
            tr("Bibliothèque de sons"),
            tr("Vos sons et musiques, partagés par les minuteurs, alarmes et programmes."),
        )
        self.playing_id = ""
        self.play_buttons: dict[str, QPushButton] = {}
        self.col.addLayout(flow(button(tr("Importer des sons…"), "action", self._import, icon="import")))
        self.col.addWidget(
            label(
                tr("Double-cliquez sur un son, ou sur la clé, pour le régler. Clic droit : écouter ou supprimer."),
                muted=True,
            )
        )
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["", tr("Nom"), tr("Durée")])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setColumnWidth(0, 88)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setMinimumHeight(380)
        self.table.cellDoubleClicked.connect(lambda row, _col: self._edit(row))
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        self.col.addWidget(self.table)
        self.finish()
        self._sounds: list[Sound] = []

    # --- list -----------------------------------------------------------------------------------------------
    def on_show(self) -> None:
        self.reload()

    def reload(self) -> None:
        self._stop()
        self._sounds = self.service.library.all()
        self.play_buttons = {}
        self.table.setRowCount(len(self._sounds))
        for r, sound in enumerate(self._sounds):
            exists = self.service.library.exists(sound.id)
            play = button("", slot=lambda s=sound: self._toggle(s), tip=tr("Écouter"), icon="play")
            play.setEnabled(exists)
            self.play_buttons[sound.id] = play
            wrench = button("", slot=lambda row=r: self._edit(row), tip=tr("Réglages du son"), icon="wrench")
            actions = QWidget()
            row_layout = QHBoxLayout(actions)
            row_layout.setContentsMargins(4, 4, 4, 4)
            row_layout.setSpacing(4)
            row_layout.addWidget(play)
            row_layout.addWidget(wrench)
            self.table.setCellWidget(r, 0, actions)
            name = QTableWidgetItem(sound.name if exists else f"{sound.name} ⚠")
            seconds = (sound.duration_ms or duration_ms(self.service.library.path_of(sound))) / 1000
            length = QTableWidgetItem(format_duration(max(1, round(seconds))) if seconds else "—")
            length.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(r, 1, name)
            self.table.setItem(r, 2, length)

    def _menu(self, pos) -> None:
        row = self.table.rowAt(pos.y())
        if 0 <= row < len(self._sounds):
            self.table.selectRow(row)
            self._sound_menu(self._sounds[row]).exec(self.table.viewport().mapToGlobal(pos))

    def _sound_menu(self, sound: Sound) -> QMenu:
        """Right click on a sound: listen to it (as if its play button were pressed) or delete it."""
        menu = QMenu(self)
        listen = menu.addAction(tr("Arrêter") if self.playing_id == sound.id else tr("Écouter"))
        listen.setEnabled(self.service.library.exists(sound.id))
        listen.triggered.connect(lambda: self._toggle(sound))
        remove = menu.addAction(tr("Supprimer"))
        remove.setEnabled(not sound.builtin)  # the sounds shipped with JellyTimer stay
        remove.triggered.connect(lambda: self._delete(sound))
        return menu

    def _delete(self, sound: Sound) -> None:
        if confirm_delete(self, self.service, sound):
            self._stop()
            self.service.delete_sound(sound.id)
            self.reload()

    def _edit(self, row: int) -> None:
        if 0 <= row < len(self._sounds):
            SoundDialog(self.service, self._sounds[row], self).exec()
            self.reload()

    # --- playing --------------------------------------------------------------------------------------------
    def _toggle(self, sound: Sound) -> None:
        if self.playing_id == sound.id:
            self._stop()
            return
        self._stop()
        resolved = self.service.library.resolve(sound.id)
        if resolved is None:
            inform(self, tr("Lecture impossible"), tr("Le fichier audio est introuvable."), warning=True)
            return
        start, end = sound.clip_start_ms, sound.clip_end_ms or None
        result = self.service.audio.preview(
            PREVIEW_KEY, ResolvedSound(resolved.path, sound.gain / 100, start, end), 100, False, 600
        )
        if not result.ok:
            inform(self, tr("Lecture impossible"), result.message, warning=True)
            return
        self.playing_id = sound.id
        self._icons()

    def _stop(self) -> None:
        self.service.audio.stop(PREVIEW_KEY)
        self.playing_id = ""
        self._icons()

    def _icons(self) -> None:
        for sound_id, play in self.play_buttons.items():
            set_icon(play, "stop" if sound_id == self.playing_id else "play")

    def update_live(self) -> None:
        if self.playing_id and not self.service.audio.is_playing(PREVIEW_KEY):
            self._stop()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._stop()
        super().hideEvent(event)

    # --- import ---------------------------------------------------------------------------------------------
    def _import(self) -> None:
        patterns = " ".join(f"*{e}" for e in AUDIO_EXTENSIONS)
        names, _ = QFileDialog.getOpenFileNames(
            self, tr("Importer des sons"), "", f"{tr('Fichiers audio')} ({patterns})"
        )
        errors = []
        for name in names:
            try:
                self.service.library.import_file(Path(name))
            except (AudioError, OSError) as exc:
                errors.append(f"{Path(name).name} : {exc}")
        if errors:
            inform(self, tr("Import impossible pour certains fichiers"), "\n".join(errors), warning=True)
        self.reload()
