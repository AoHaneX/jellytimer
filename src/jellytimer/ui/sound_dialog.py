"""Edit one sound of the library: name, volume and the part that plays (waveform with two draggable lines)."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLineEdit, QSlider, QWidget

from ..core.waveform import duration_ms, peaks
from ..models.sound import Sound
from ..platform.mci import AudioError
from ..services.audio import ResolvedSound
from .clip_editor import ClipEditor
from .dialogs import PlacedDialog, _scrolling
from .theme import paint_backdrop, tr
from .widgets import ask, button, inform, label, row, set_icon, show_child

PREVIEW_KEY = "library-preview"


def clock(ms: int) -> str:
    seconds, millis = divmod(max(0, ms), 1000)
    return f"{seconds // 60:d}:{seconds % 60:02d}.{millis // 100}"


def confirm_delete(parent: QWidget, service, sound: Sound) -> bool:
    """Ask before removing a sound from the library, naming what uses it (those settings fall back to the default)."""
    usages = service.sound_usages(sound.id)
    text = tr("Supprimer « {n} » de la bibliothèque ?").format(n=sound.name)
    if usages:
        text += "\n\n" + tr("Il est utilisé par :") + "\n• " + "\n• ".join(usages)
        text += "\n\n" + tr("Ces réglages passeront au son par défaut.")
    return ask(parent, tr("Supprimer le son"), text, tr("Supprimer"), danger=True)


class SoundDialog(PlacedDialog):
    def __init__(self, service, sound: Sound, parent=None) -> None:
        super().__init__(parent)
        self.service, self.sound = service, sound
        self.deleted = False
        self.editable = not sound.builtin
        self.setWindowTitle(tr("Son : {n}").format(n=sound.name))
        self.setMinimumSize(360, 420)
        self.resize(400, 520)
        self.name = QLineEdit(sound.name)
        self.name.setMaxLength(120)
        self.name.setEnabled(self.editable)
        duration = sound.duration_ms or duration_ms(service.library.path_of(sound)) or self._probe()
        self.editor = ClipEditor()
        self.editor.set_sound(peaks(service.library.path_of(sound)), duration, sound.clip_start_ms, sound.clip_end_ms)
        self.editor.setEnabled(self.editable)
        self.editor.changed.connect(self._clip_moved)
        self.clip_label = label("")
        self.play = button(tr("Préécouter"), "primary", self._toggle_play, icon="play")
        self.gain = QSlider(Qt.Orientation.Horizontal)
        self.gain.setRange(0, 200)
        self.gain.setValue(sound.gain)
        self.gain.setEnabled(self.editable)
        self.gain_label = label(f"{sound.gain} %")
        self.gain.valueChanged.connect(lambda v: self.gain_label.setText(f"{v} %"))
        usages = service.sound_usages(sound.id)
        used = tr("Utilisé par : ") + ", ".join(usages) if usages else tr("Non utilisé pour l'instant.")
        note = label(
            tr("Son fourni avec JellyTimer : il ne peut pas être modifié.") if sound.builtin else used, muted=True
        )
        self.delete = button(tr("Supprimer ce son"), "danger", self._delete, icon="delete")
        show_child(self.delete, self.editable)

        layout = _scrolling(
            self,
            label(tr("Nom"), muted=True),
            self.name,
            label(tr("Partie jouée (déplacez les lignes verte et rouge)"), muted=True),
            self.editor,
            self.clip_label,
            self._wrap(row(self.play, None)),
            label(tr("Volume du son"), muted=True),
            self._wrap(row(self.gain, self.gain_label)),
            note,
        )
        # No "Annuler": closing the window with the cross or Escape already leaves everything as it was.
        done = button(tr("Enregistrer") if self.editable else tr("Fermer"), "action", self.accept)
        layout.addLayout(row(None, self.delete, done) if self.editable else row(None, done))
        self._ticker = QTimer(self)
        self._ticker.timeout.connect(self._tick)
        self._ticker.start(80)
        self._clip_moved(*self.editor.clip())

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        paint_backdrop(self, "son.webp")

    @staticmethod
    def _wrap(layout) -> QWidget:
        holder = QWidget()
        holder.setLayout(layout)
        layout.setContentsMargins(0, 0, 0, 0)
        return holder

    # --- clip & preview ---------------------------------------------------------------------------------------
    def _probe(self) -> int:
        try:
            return self.service.audio.backend.probe(self.service.library.path_of(self.sound))
        except AudioError:
            return 0

    def _clip_moved(self, start: int, end: int) -> None:
        self.clip_label.setText(
            tr("Début {a} · Fin {b} · durée {d}").format(a=clock(start), b=clock(end), d=clock(end - start))
        )
        if self._playing():
            self._stop()

    def _playing(self) -> bool:
        return self.service.audio.is_playing(PREVIEW_KEY)

    def _toggle_play(self) -> None:
        if self._playing():
            self._stop()
            return
        resolved = self.service.library.resolve(self.sound.id)
        if resolved is None:
            inform(self, tr("Lecture impossible"), tr("Le fichier audio est introuvable."), warning=True)
            return
        start, end = self.editor.clip()
        full = start == 0 and end >= self.editor.duration_ms
        sound = ResolvedSound(resolved.path, self.gain.value() / 100, start, None if full else end)
        result = self.service.audio.preview(PREVIEW_KEY, sound, 100, False, 600)
        if not result.ok:
            inform(self, tr("Lecture impossible"), result.message, warning=True)
        self._t0, self._origin = time.monotonic(), start
        self._buttons()

    def _stop(self) -> None:
        self.service.audio.stop(PREVIEW_KEY)
        self.editor.set_playhead(None)
        self._buttons()

    def _buttons(self) -> None:
        playing = self._playing()
        self.play.setText(tr("Arrêter") if playing else tr("Préécouter"))
        set_icon(self.play, "stop" if playing else "play")

    def _tick(self) -> None:
        if self.play.text() != tr("Arrêter"):
            return
        if not self._playing():
            self._stop()
        else:
            self.editor.set_playhead(self._origin + int((time.monotonic() - self._t0) * 1000))

    # --- result -----------------------------------------------------------------------------------------------
    def _delete(self) -> None:
        if confirm_delete(self, self.service, self.sound):
            self._stop()
            self.service.delete_sound(self.sound.id)
            self.deleted = True
            super().accept()

    def accept(self) -> None:
        self._stop()
        if self.editable:
            start, end = self.editor.clip()
            full = start == 0 and end >= self.editor.duration_ms
            self.service.library.update(
                self.sound.id,
                name=self.name.text().strip() or self.sound.name,
                gain=self.gain.value(),
                clip_start_ms=0 if full else start,
                clip_end_ms=0 if full else end,
            )
        super().accept()

    def reject(self) -> None:
        self._stop()
        super().reject()

    def done(self, result: int) -> None:
        self._ticker.stop()
        self._stop()
        super().done(result)
