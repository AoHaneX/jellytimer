"""The log file and the last-resort exception hook (tests never leave their own hook or handler behind)."""

from __future__ import annotations

import logging
import sys

import pytest

from jellytimer import diagnostics


@pytest.fixture
def installed(tmp_path):
    previous = sys.excepthook
    shown: list[str] = []
    log_file = diagnostics.install(tmp_path, shown.append)
    yield log_file, shown
    diagnostics.uninstall()
    sys.excepthook = previous


def test_an_unhandled_exception_is_logged_and_announced_once(installed):
    log_file, shown = installed
    for _ in range(2):
        try:
            raise RuntimeError("boom-test")
        except RuntimeError:
            sys.excepthook(*sys.exc_info())
    text = log_file.read_text(encoding="utf-8")
    assert text.count("RuntimeError: boom-test") == 2 and "Traceback" in text
    assert len(shown) == 1 and str(log_file) in shown[0]


def test_warnings_of_the_application_go_to_the_log_file(installed):
    log_file, _ = installed
    logging.getLogger("jellytimer").warning("base récupérée")
    assert "base récupérée" in log_file.read_text(encoding="utf-8")
    assert log_file.name == "jellytimer.log"
