"""Audio playback through the Windows MCI (winmm) API, with ctypes only.

QtMultimedia is not part of PySide6-Essentials and would add tens of megabytes; MCI plays WAV and MP3
(and, depending on the installed Windows codecs, M4A/WMA/AAC) with no extra dependency. Whether a file really
plays is checked with ``probe`` at import time rather than assumed from its extension.
"""

from __future__ import annotations

import ctypes
import queue
import sys
import threading
from collections.abc import Callable
from concurrent.futures import Future
from pathlib import Path
from typing import Any


class AudioError(RuntimeError):
    """The file cannot be opened or played."""


def _mci_type(path: Path) -> str:
    return "waveaudio" if path.suffix.lower() == ".wav" else "mpegvideo"


class MciBackend:
    """MCI devices belong to the thread that opened them, and ``open``, ``play`` and ``close`` take 20 to 80 ms: a
    window that animates while a sound loops would stutter at every restart. So one worker thread owns every device.
    ``probe`` and ``play`` wait for it (their errors reach the caller); stopping, volume changes and loop restarts are
    only posted, and ``is_playing`` reads what the worker last saw, so the interface thread never waits for them."""

    POLL_S = 0.04  # how often the worker looks at the playing devices

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise AudioError("MCI is only available on Windows")
        self._winmm = ctypes.WinDLL("winmm")  # type: ignore[attr-defined,unused-ignore]
        self._send = self._winmm.mciSendStringW
        self._send.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p]
        self._send.restype = ctypes.c_uint
        self._err = self._winmm.mciGetErrorStringW
        self._err.argtypes = [ctypes.c_uint, ctypes.c_wchar_p, ctypes.c_uint]
        self._counter = 0
        self._aliases: dict[int, str] = {}  # worker thread only
        self._clips: dict[int, str] = {}  # handle -> the "from .. to .." of its play command, worker thread only
        self._state: dict[int, bool] = {}  # handle -> is it playing; written by the worker, read by anyone
        self._jobs: queue.SimpleQueue[Callable[[], None]] = queue.SimpleQueue()
        threading.Thread(target=self._run, name="jellytimer-mci", daemon=True).start()

    # --- the worker thread -------------------------------------------------------------------------------------
    def _run(self) -> None:
        while True:
            try:
                self._jobs.get(timeout=self.POLL_S)()
            except queue.Empty:
                for handle, alias in list(self._aliases.items()):
                    self._state[handle] = self._mode(alias) == "playing"
            except Exception:  # noqa: BLE001  # nosec B110 - a failed posted job must never end the worker
                pass

    def _ask(self, job: Callable[[], Any]) -> Any:
        """Run ``job`` on the worker and wait for its result (or its AudioError)."""
        done: Future = Future()

        def run() -> None:
            try:
                done.set_result(job())
            except BaseException as error:  # noqa: BLE001 - handed to the caller
                done.set_exception(error)

        self._jobs.put(run)
        return done.result()

    def _post(self, job: Callable[[], None]) -> None:
        self._jobs.put(job)

    def _command(self, text: str, want_reply: bool = False) -> str:
        buffer = ctypes.create_unicode_buffer(256)
        code = self._send(text, buffer, 255, None)
        if code:
            message = ctypes.create_unicode_buffer(256)
            self._err(code, message, 255)
            raise AudioError(message.value or f"MCI error {code}")
        return buffer.value if want_reply else ""

    def _mode(self, alias: str) -> str:
        try:
            return self._command(f"status {alias} mode", want_reply=True)
        except AudioError:
            return ""

    def _open(self, path: Path) -> str:
        if not path.is_file():
            raise AudioError(f"Fichier introuvable : {path.name}")
        self._counter += 1
        alias = f"jt{self._counter}"
        self._command(f'open "{path}" type {_mci_type(path)} alias {alias}')
        try:
            self._command(f"set {alias} time format milliseconds")
        except AudioError:
            self._command(f"close {alias}")
            raise
        return alias

    def _apply_volume(self, alias: str, volume: float) -> None:
        try:
            self._command(f"setaudio {alias} volume to {int(max(0.0, min(1.0, volume)) * 1000)}")
        except AudioError:
            pass  # a device without volume control plays at the system level

    def _close(self, handle: int) -> None:
        alias = self._aliases.pop(handle, None)
        self._clips.pop(handle, None)
        self._state.pop(handle, None)
        if alias is None:
            return
        for command in (f"stop {alias}", f"close {alias}"):
            try:
                self._command(command)
            except AudioError:
                pass

    # --- the interface ---------------------------------------------------------------------------------------
    def probe(self, path: Path) -> int:
        """Duration in milliseconds; raises AudioError when the file cannot be played."""

        def job() -> int:
            alias = self._open(path)
            try:
                length = int(self._command(f"status {alias} length", want_reply=True) or 0)
            finally:
                self._command(f"close {alias}")
            if length <= 0:
                raise AudioError("Durée du fichier audio inconnue")
            return length

        return self._ask(job)

    def play(self, path: Path, volume: float, start_ms: int = 0, end_ms: int | None = None) -> int:
        def job() -> int:
            alias = self._open(path)
            clip = f"from {max(0, start_ms)}" + (f" to {end_ms}" if end_ms and end_ms > start_ms else "")
            try:
                self._apply_volume(alias, volume)
                self._command(f"play {alias} {clip}")
            except AudioError:
                self._command(f"close {alias}")
                raise
            handle = self._counter
            self._aliases[handle], self._clips[handle], self._state[handle] = alias, clip, True
            return handle

        return self._ask(job)

    def restart(self, handle: int) -> None:
        """Play the same clip again on the already open device. AudioError when the handle is gone."""
        if handle not in self._state:
            raise AudioError("Son déjà arrêté")
        self._state[handle] = True

        def job() -> None:
            alias = self._aliases.get(handle)
            try:
                if alias is None:
                    raise AudioError("Son déjà arrêté")
                self._command(f"play {alias} {self._clips[handle]}")
            except AudioError:
                self._close(handle)  # the next look finds it gone and ends the sound

        self._post(job)

    def set_volume(self, handle: int, volume: float) -> None:
        if handle in self._state:
            self._post(lambda: self._apply_volume(self._aliases[handle], volume) if handle in self._aliases else None)

    def is_playing(self, handle: int) -> bool:
        return self._state.get(handle, False)

    def stop(self, handle: int) -> None:
        self._state.pop(handle, None)
        self._post(lambda: self._close(handle))
