"""Nap page: organise a nap (rest, fall-asleep margin, wake-up sound) and keep the usual ones."""

from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QVBoxLayout

from ...core.formatting import format_duration
from ...models.program import ICONS, Program, nap_program
from ...models.sound import SoundPlan
from ..dialogs import ProgramDialog
from ..theme import tr
from ..widgets import (
    DurationEdit,
    MenuEntry,
    Panel,
    SoundPlanEditor,
    WrapCheck,
    ask,
    attach_menu,
    button,
    flow,
    inform,
    label,
    row,
    set_icon,
)
from .base import Page, clear_layout


def _summary(program: Program) -> str:
    margin = program.params.get("margin_min")
    text = format_duration(program.total_seconds)
    return text + (" · " + tr("dont {m} min d'endormissement").format(m=margin) if margin else "")


class NapPage(Page):
    key = "nap"

    def __init__(self, ctx) -> None:
        super().__init__(ctx, tr("Sieste"), tr("Organisez une sieste, et gardez celles que vous refaites souvent."))
        self.col.addWidget(self._build_nap())
        self.saved = Panel(tr("Mes siestes"))
        self.saved_list = QVBoxLayout()
        self.saved.add(self.saved_list)
        self.col.addWidget(self.saved)
        self.finish()

    # --- saved naps -----------------------------------------------------------------------------------------
    def on_show(self) -> None:
        self.rebuild()
        self._nap_summary()
        self.nap_sound.reload_sounds()

    def rebuild(self) -> None:
        clear_layout(self.saved_list)
        naps = [p for p in self.service.programs if p.kind == "nap"]
        for program in naps:
            self.saved_list.addWidget(self._program_row(program))
        if not naps:
            self.saved_list.addWidget(label(tr("Aucune sieste enregistrée."), muted=True))
        self.saved_list.addWidget(button(tr("Restaurer les siestes prédéfinies"), slot=self._restore_defaults))

    def _program_row(self, program: Program) -> QFrame:
        holder = QFrame()
        badge = label(ICONS.get(program.icon, program.icon))  # the program's colour and icon, centred in a round chip
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setFixedSize(38, 38)
        badge.setStyleSheet(
            f"color: {program.color}; font-size: 18px; border: 1px solid {program.color}; border-radius: 19px;"
            " background: rgba(255, 255, 255, 14);"
        )
        name = label(program.name, role="section")
        info = QVBoxLayout()
        info.setSpacing(0)
        info.addWidget(name)
        info.addWidget(
            label(
                _summary(program),
                muted=True,
                wrap=True,
            )
        )
        star = self._tool(
            "star_on" if program.favorite else "star",
            "Retirer des favoris" if program.favorite else "Ajouter aux favoris",
            lambda p=program: self._favorite(p),
            tone="gold" if program.favorite else "default",
        )
        top = row(badge, spacing=10)
        top.addLayout(info, 1)
        top.addWidget(star, 0, Qt.AlignmentFlag.AlignTop)
        actions = row(button(tr("Lancer"), "primary", lambda p=program: self._run(p), icon="play"), None, spacing=4)
        for icon_name, tip, slot in (
            ("edit", "Modifier", lambda p=program: self._edit(p)),
            ("copy", "Dupliquer", lambda p=program: self._duplicate(p)),
            ("up", "Monter", lambda p=program: self._move(p, -1)),
            ("down", "Descendre", lambda p=program: self._move(p, 1)),
            ("delete", "Supprimer", lambda p=program: self._delete(p)),
        ):
            actions.addWidget(self._tool(icon_name, tip, slot, "danger" if icon_name == "delete" else ""))
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 6)
        layout.setSpacing(4)
        layout.addLayout(top)
        layout.addLayout(actions)
        attach_menu(holder, lambda: self._menu(program))
        return holder

    def _menu(self, program: Program) -> list[MenuEntry]:
        """Right click on a program: everything its buttons do."""
        return [
            (tr("Lancer"), lambda: self._run(program), True),
            None,
            (tr("Modifier"), lambda: self._edit(program), True),
            (tr("Dupliquer"), lambda: self._duplicate(program), True),
            (tr("Retirer des favoris") if program.favorite else tr("Ajouter aux favoris"),
             lambda: self._favorite(program), True),
            (tr("Monter"), lambda: self._move(program, -1), True),
            (tr("Descendre"), lambda: self._move(program, 1), True),
            None,
            (tr("Supprimer"), lambda: self._delete(program), True),
        ]  # fmt: skip

    @staticmethod
    def _tool(icon_name, tip, slot, role="", tone=""):
        """A square icon button: one line of five of them plus "Lancer" fits the narrowest window."""
        b = button("", role, slot, tip=tr(tip), icon=icon_name)
        if tone:
            set_icon(b, icon_name, tone)
        b.setFixedWidth(32)
        return b

    def _edit(self, program: Program) -> None:
        if ProgramDialog(self.service, program, None, self).exec():
            self.rebuild()

    def _duplicate(self, program: Program) -> None:
        self.service.duplicate_program(program.id)
        self.rebuild()

    def _favorite(self, program: Program) -> None:
        program.favorite = not program.favorite
        self.service.save_program(program)
        self.rebuild()

    def _move(self, program: Program, delta: int) -> None:
        self.service.move_program(program.id, delta)
        self.rebuild()

    def _delete(self, program: Program) -> None:
        if ask(self, tr("Supprimer le programme"), tr("Supprimer « {n} » ?").format(n=program.name), tr("Supprimer")):
            self.service.delete_program(program.id)
            self.rebuild()

    def _restore_defaults(self) -> None:
        count = self.service.restore_default_programs("nap")
        inform(self, tr("Siestes prédéfinies"), tr("{n} sieste(s) restaurée(s).").format(n=count))
        self.rebuild()

    def _run(self, program: Program) -> None:
        self.ctx.run_program(program.id)

    # --- nap ------------------------------------------------------------------------------------------------
    def _build_nap(self) -> QFrame:
        box = QFrame()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        panel = Panel(tr("Préparer une sieste"))
        panel.add(
            label(
                tr(
                    "La marge d'endormissement s'ajoute à la durée de repos souhaitée. JellyTimer ne détecte pas "
                    "l'endormissement réel."
                ),
                muted=True,
                wrap=True,
            )
        )
        self.nap_rest = DurationEdit(30 * 60, max_hours=10)
        self.nap_rest.s.hide()
        self.nap_rest.set_seconds(30 * 60)
        self.nap_margin_on = WrapCheck(tr("Ajouter une marge d'endormissement"))
        self.nap_margin = DurationEdit(10 * 60, max_hours=2)
        self.nap_margin.s.hide()
        self.nap_margin_on.setChecked(True)
        self.nap_sound = SoundPlanEditor(self.service, SoundPlan("builtin:sunrise", 80, True, 120, 30), fade=True)
        self.nap_snooze = DurationEdit(0, max_hours=0)
        self.nap_snooze.h.hide()
        self.nap_snooze.s.hide()
        self.nap_summary = label("", role="accent", wrap=True)
        panel.add(label(tr("Durée de repos souhaitée"), muted=True))
        panel.add(self.nap_rest)
        panel.add(self.nap_margin_on)
        panel.add(self.nap_margin)
        panel.add(label(tr("Report de sonnerie (0 = aucun)"), muted=True))
        panel.add(self.nap_snooze)
        panel.add(self.nap_sound)
        panel.add(self.nap_summary)
        panel.add(flow(
            button(tr("Démarrer la sieste"), "action", self._start_nap),
            button(tr("Enregistrer"), slot=self._save_nap,
                   tip=tr("Garder cette sieste dans « Mes siestes » et sur l'accueil"))))  # fmt: skip
        layout.addWidget(panel)
        for signal in (
            self.nap_rest.m.valueChanged,
            self.nap_rest.h.valueChanged,
            self.nap_margin.m.valueChanged,
            self.nap_margin.h.valueChanged,
            self.nap_margin_on.toggled,
        ):
            signal.connect(self._nap_summary)
        return box

    def _nap_values(self) -> tuple[int, int]:
        margin = self.nap_margin.seconds() // 60 if self.nap_margin_on.isChecked() else 0
        return max(1, self.nap_rest.seconds() // 60), margin

    def _nap_summary(self) -> None:
        self.nap_margin.setEnabled(self.nap_margin_on.isChecked())
        rest, margin = self._nap_values()
        wake = datetime.now() + timedelta(minutes=rest + margin)
        self.nap_summary.setText(
            tr("Endormissement : {m} min + repos : {r} min → sonnerie après {t} min, vers {w}.").format(
                m=margin, r=rest, t=rest + margin, w=wake.strftime("%H:%M")
            )
        )

    def _nap(self, name: str) -> Program:
        rest, margin = self._nap_values()
        sound = self.nap_sound.plan()
        return nap_program(name=name, rest_min=rest, margin_min=margin, ramp_s=sound.fade_in_s,
                           snooze_min=self.nap_snooze.seconds() // 60, sound=sound)  # fmt: skip

    def _start_nap(self) -> None:
        rest, margin = self._nap_values()
        program = self._nap(tr("Sieste {r} min").format(r=rest))
        self.service.start_program(program)
        self.ctx.goto("home")

    def _save_nap(self) -> None:
        rest, margin = self._nap_values()
        name = tr("Sieste {r} min").format(r=rest) + (tr(" (+{m} min)").format(m=margin) if margin else "")
        program = self._nap(name)
        program.favorite = True
        self.service.save_program(program)
        self.rebuild()
        self.ctx.toast(tr("Sieste enregistrée dans « Mes siestes »."))
