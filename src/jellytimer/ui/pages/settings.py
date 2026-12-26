"""Settings: general, windows and background, appearance, alarms, shortcuts, data, about."""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

from PySide6 import __version__ as pyside_version
from PySide6.QtCore import Qt, QUrl, qVersion
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QKeySequenceEdit,
    QLabel,
    QPushButton,
    QSlider,
    QTextBrowser,
    QVBoxLayout,
)

from ... import __version__
from ...models.settings import SHORTCUT_ACTIONS, Shortcut, default_shortcuts
from ...paths import asset, data_dir
from ...platform.hotkeys import find_conflicts
from ...services.backup import BackupError, export_backup, restore_backup
from ..theme import DANGER, WARNING, tr
from ..widgets import Panel, WrapCheck, ask, button, flow, inform, label, row
from .base import Page


class LegalDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Licences et mentions"))
        self.resize(760, 560)
        view = QTextBrowser()
        parts = []
        for name in ("LICENSE.txt", "THIRD_PARTY_NOTICES.md", "ASSETS.md"):
            path = asset("legal", name)
            if path.is_file():
                parts.append(f"===== {name} =====\n\n{path.read_text(encoding='utf-8')}")
        ofl = asset("licenses", "chakra-petch-OFL.txt")
        if ofl.is_file():
            parts.append("===== chakra-petch-OFL.txt =====\n\n" + ofl.read_text(encoding="utf-8"))
        view.setPlainText("\n\n".join(parts) or tr("Fichiers de licence introuvables."))
        layout = QVBoxLayout(self)
        layout.addWidget(view)
        layout.addWidget(button(tr("Fermer"), "action", self.accept))


class SettingsPage(Page):
    key = "settings"

    def __init__(self, ctx) -> None:
        super().__init__(ctx, tr("Paramètres"), tr("Les préférences sont enregistrées automatiquement."))
        self._loading = True

        general = Panel(tr("Sons"))
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume_label = label("")
        self.volume.valueChanged.connect(self._volume)
        self.default_sound = QComboBox()
        self.default_sound.currentIndexChanged.connect(self._default_sound)
        general.add(label(tr("Volume général"), muted=True))
        general.add(row(self.volume, self.volume_label, button(tr("Tester"), slot=self._test_volume)))
        general.add(label(tr("Son de notification par défaut"), muted=True))
        general.add(self.default_sound)
        self.col.addWidget(general)

        background = Panel(tr("Fenêtres"))
        self.status = label("", role="accent", wrap=True)
        background.add(self.status)
        background.add(
            self._check(
                tr("Fermer la fenêtre sans arrêter l'application (reste dans la zone de notification)"), "close_to_tray"
            )
        )
        self.autostart = WrapCheck(tr("Démarrer avec Windows (en arrière-plan)"))
        self.autostart.toggled.connect(self._autostart)
        background.add(self.autostart)
        background.add(self._check(tr("Notifications Windows"), "system_notifications"))
        background.add(
            self._check(tr("Ouvrir une mini-fenêtre au lancement d'un minuteur ou d'une session"), "auto_popups")
        )
        self.col.addWidget(background)

        assistants = Panel(tr("Assistants IA"))
        assistants.add(
            label(
                tr(
                    "ReefKit Tools permet à un assistant de piloter JellyTimer (minuteurs, alarmes, programmes, sons). "
                    "Ses droits se règlent dans ReefKit Tools ; décochez cette case pour couper tout accès."
                ),
                muted=True,
                wrap=True,
            )  # fmt: skip
        )
        assistants.add(self._check(tr("Autoriser les assistants IA (ReefKit Tools)"), "assistant_api"))
        self.col.addWidget(assistants)

        look = Panel(tr("Apparence"))
        look.add(self._check(tr("Activer les animations"), "animations"))
        self.col.addWidget(look)

        self.shortcuts = Panel(tr("Raccourcis clavier"))
        self.shortcuts.add(label(
            tr("Un raccourci fonctionne quand JellyTimer est au premier plan. Cochez « Global » pour qu'il fonctionne aussi "
               "dans les autres applications : JellyTimer enregistre alors uniquement ce raccourci auprès de Windows, "
               "il n'observe jamais le clavier."), muted=True, wrap=True))  # fmt: skip
        self.editors: dict[str, QKeySequenceEdit] = {}
        self.globals: dict[str, QCheckBox] = {}
        self.state: dict[str, QLabel] = {}
        self.resets: dict[str, QPushButton] = {}
        for action, (text, default) in SHORTCUT_ACTIONS.items():
            edit = QKeySequenceEdit()
            edit.setMaximumSequenceLength(1)
            edit.editingFinished.connect(lambda a=action: self._shortcut_changed(a))
            check = WrapCheck(tr("Global"))
            check.toggled.connect(lambda _on, a=action: self._shortcut_changed(a))
            holder = label("", muted=True)
            self.editors[action], self.globals[action], self.state[action] = edit, check, holder
            self.shortcuts.add(label(tr(text), wrap=True))
            reset = button(
                "", slot=lambda a=action: self._reset_shortcut(a), icon="undo",
                tip=tr("Rétablir le raccourci par défaut ({k})").format(k=default),
            )  # fmt: skip
            reset.setFixedWidth(36)
            self.resets[action] = reset
            self.shortcuts.add(row(edit, check, reset))
            self.shortcuts.add(holder)
        self.shortcuts.add(flow(button(tr("Rétablir les raccourcis"), slot=self._reset_shortcuts)))
        self.col.addWidget(self.shortcuts)

        data = Panel(tr("Données et sauvegardes"))
        data.add(
            label(
                tr("Dossier des données : {p}").format(p=str(data_dir()).replace("\\", "\\\u200b")),
                muted=True,
                wrap=True,
            )
        )  # zero-width space: lets a long path wrap
        data.add(flow(button(tr("Ouvrir le dossier"), slot=self._open_data),
                      button(tr("Sauvegarder…"), slot=self._backup), button(tr("Restaurer…"), slot=self._restore),
                      button(tr("Réinitialiser les préférences"), "danger", self._reset_prefs)))  # fmt: skip
        self.col.addWidget(data)

        about = Panel(tr("À propos"))
        about.add(label(f"JellyTimer {__version__}", role="section"))
        about.add(label(
            tr("Minuteurs, chronomètre, alarmes, Pomodoro et programmes — 100 % local : aucun compte, aucune connexion, "
               "aucune télémétrie. Fait partie de la suite ReefKit."), muted=True, wrap=True))  # fmt: skip
        about.add(label(f"Qt {qVersion()} · PySide6 {pyside_version} · Python {sys.version.split()[0]}", muted=True))
        about.add(flow(button(tr("Licences et mentions"), slot=lambda: LegalDialog(self).exec())))
        self.col.addWidget(about)
        self.finish()
        self._loading = False

    # --- helpers --------------------------------------------------------------------------------------------
    def _check(self, text: str, attr: str) -> QCheckBox:
        box = WrapCheck(text)
        box.setProperty("attr", attr)
        box.toggled.connect(lambda on, a=attr: self._set(a, on))
        return box

    def _set(self, attr: str, value) -> None:
        if self._loading:
            return
        setattr(self.service.settings, attr, value)
        self.service.save_settings()
        self.ctx.apply_settings()
        self._status()

    # --- loading --------------------------------------------------------------------------------------------
    def on_show(self) -> None:
        s = self.service.settings
        self._loading = True
        self.volume.setValue(s.master_volume)
        self.volume_label.setText(f"{s.master_volume} %")
        self.default_sound.clear()
        for sound in self.service.library.all():
            self.default_sound.addItem(sound.name, sound.id)
        self.default_sound.setCurrentIndex(max(0, self.default_sound.findData(s.default_sound_id)))
        for box in self.content.findChildren(QCheckBox):
            attr = box.property("attr")
            if attr:
                box.setChecked(getattr(s, attr))
        self.autostart.setChecked(self.ctx.autostart.is_enabled())
        for action, shortcut in s.shortcuts.items():
            self.editors[action].setKeySequence(shortcut.key)
            self.globals[action].setChecked(shortcut.global_)
        self._loading = False
        self._status()
        self._shortcut_states()

    def _status(self) -> None:
        s = self.service.settings
        if s.close_to_tray and self.ctx.tray_available:
            self.status.setText(
                tr(
                    "● Fermer la fenêtre laisse JellyTimer actif dans la zone de notification : vos alarmes "
                    "et minuteurs continuent. Utilisez « Quitter » du menu de l'icône pour l'arrêter."
                )
            )
        else:
            self.status.setText(
                tr(
                    "● Fermer la fenêtre quitte JellyTimer : les alarmes ne sonneront plus tant qu'il n'est pas relancé."
                )
            )

    # --- handlers -------------------------------------------------------------------------------------------
    def _volume(self, value: int) -> None:
        self.volume_label.setText(f"{value} %")
        self._set("master_volume", value)

    def _test_volume(self) -> None:
        from ...models.sound import SoundPlan

        self.service.audio.play("settings-test", SoundPlan("default", 100, False, 4))

    def _default_sound(self) -> None:
        if self.default_sound.currentData():
            self._set("default_sound_id", self.default_sound.currentData())

    def _autostart(self, on: bool) -> None:
        if self._loading:
            return
        try:
            self.ctx.autostart.set_enabled(on)
        except OSError as exc:
            inform(self, tr("Démarrage avec Windows"), str(exc), warning=True)
        self.service.settings.start_with_windows = self.ctx.autostart.is_enabled()
        self.service.save_settings()
        self._loading = True
        self.autostart.setChecked(self.service.settings.start_with_windows)
        self._loading = False

    def _shortcut_changed(self, action: str) -> None:
        if self._loading:
            return
        key = self.editors[action].keySequence().toString()
        self.service.settings.shortcuts[action] = Shortcut(key, self.globals[action].isChecked())
        self.service.save_settings()
        self.ctx.apply_settings()
        self._shortcut_states()

    def _shortcut_states(self) -> None:
        shortcuts = self.service.settings.shortcuts
        conflicts = {a: others for actions in find_conflicts(shortcuts).values() for a in actions
                     for others in [[x for x in actions if x != a]]}  # fmt: skip
        problems = self.ctx.hotkey_problems
        for action, holder in self.state.items():
            self.resets[action].setEnabled(
                shortcuts[action] != default_shortcuts()[action]
            )  # already the default: nothing to undo
            if action in conflicts:
                names = ", ".join(SHORTCUT_ACTIONS[o][0] for o in conflicts[action])
                holder.setText(tr("⚠ Conflit avec : ") + names)
                holder.setStyleSheet(f"color: {DANGER};")
            elif action in problems:
                holder.setText("⚠ " + problems[action])
                holder.setStyleSheet(f"color: {WARNING};")
            elif shortcuts[action].global_ and shortcuts[action].key:
                holder.setText(tr("Global actif"))
                holder.setStyleSheet("")
            elif not shortcuts[action].key:
                holder.setText(tr("Aucun raccourci"))
                holder.setStyleSheet("")
            else:
                holder.setText(tr("Dans la fenêtre"))
                holder.setStyleSheet("")

    def _reset_shortcut(self, action: str) -> None:
        self.service.settings.shortcuts[action] = default_shortcuts()[action]
        self.service.save_settings()
        self.ctx.apply_settings()
        self.on_show()

    def _reset_shortcuts(self) -> None:
        self.service.settings.shortcuts = default_shortcuts()
        self.service.save_settings()
        self.ctx.apply_settings()
        self.on_show()

    def _open_data(self) -> None:
        data_dir().mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(data_dir())))

    def _backup(self) -> None:
        default = f"jellytimer-sauvegarde-{datetime.now():%Y%m%d}.zip"
        name, _ = QFileDialog.getSaveFileName(self, tr("Sauvegarder les données"), default, "ZIP (*.zip)")
        if name:
            try:
                export_backup(self.service, Path(name))
                inform(self, tr("Sauvegarde"), tr("Sauvegarde enregistrée."))
            except OSError as exc:
                inform(self, tr("Sauvegarde impossible"), str(exc), warning=True)

    def _restore(self) -> None:
        name, _ = QFileDialog.getOpenFileName(self, tr("Restaurer une sauvegarde"), "", "ZIP (*.zip)")
        if not name:
            return
        if not ask(
            self,
            tr("Restaurer"),
            tr(
                "Restaurer cette sauvegarde remplacera vos alarmes, programmes, sons importés, "
                "historique et préférences. Continuer ?"
            ),
            tr("Restaurer"),
        ):
            return
        try:
            summary = restore_backup(self.service, Path(name))
        except (BackupError, OSError) as exc:
            inform(self, tr("Restauration impossible"), str(exc), warning=True)
            return
        self.ctx.apply_settings()
        self.ctx.refresh_all()
        inform(
            self,
            tr("Restauration"),
            tr(
                "{a} alarme(s), {p} programme(s), {s} son(s), {h} entrée(s) d'historique restaurés "
                "({k} élément(s) ignoré(s))."
            ).format(a=summary.alarms, p=summary.programs, s=summary.sounds, h=summary.history, k=summary.skipped),
        )

    def _reset_prefs(self) -> None:
        if ask(
            self,
            tr("Réinitialiser"),
            tr("Rétablir toutes les préférences par défaut ? Vos données ne sont pas touchées."),
            tr("Réinitialiser"),
        ):
            try:
                self.ctx.autostart.set_enabled(False)
            except OSError:
                pass
            self.service.reset_settings()
            self.ctx.apply_settings()
            self.on_show()
