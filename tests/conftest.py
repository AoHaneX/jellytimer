"""Test isolation: no real sound, no registry write, no desktop hotkey, no user profile access."""

from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from jellytimer.core.clock import FakeClock
from jellytimer.services.app_service import JellyTimerService
from jellytimer.services.audio import FakeAudioBackend
from jellytimer.storage.database import Database


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def isolated_profile(tmp_path, monkeypatch):
    profile = tmp_path / "profile"
    profile.mkdir()
    monkeypatch.setenv("JELLYTIMER_DATA_DIR", str(profile / "JellyTimer"))
    monkeypatch.setenv("LOCALAPPDATA", str(profile / "Local"))
    monkeypatch.setenv("APPDATA", str(profile / "Roaming"))
    from jellytimer.platform import mci

    def no_real_audio(self, *args, **kwargs):  # pragma: no cover - only reached by a faulty test
        raise AssertionError("tests must never use the real audio backend")

    monkeypatch.setattr(mci.MciBackend, "__init__", no_real_audio)
    yield profile


class Env:
    """A service wired to a fake clock and a fake audio backend, on a temporary database."""

    def __init__(self, tmp_path: Path, start: datetime | None = None) -> None:
        self.dir = tmp_path / "data"
        self.clock = FakeClock(start or datetime(2026, 1, 5, 8, 0, 0))  # a Monday
        self.backend = FakeAudioBackend()
        self.events: list = []
        self.service = self.open()

    def open(self) -> JellyTimerService:
        service = JellyTimerService(Database(self.dir / "jellytimer.db"), self.clock, self.backend, self.dir)
        service.add_listener(self.events.append)
        self.service = service
        return service

    def restart(self) -> JellyTimerService:
        self.service.shutdown()
        return self.open()

    def advance(self, seconds: float, step: float = 1.0) -> None:
        """Move time forward the way the UI would: small steps, each followed by a tick."""
        remaining = seconds
        while remaining > 0:
            delta = min(step, remaining)
            self.clock.advance(delta)
            self.service.tick()
            remaining -= delta

    def of(self, event_type):
        return [e for e in self.events if isinstance(e, event_type)]


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)
