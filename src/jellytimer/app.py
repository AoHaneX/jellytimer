"""Application bootstrap: command line, single instance, service wiring, ``--self-test``."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from . import __version__
from .paths import asset, data_dir

APP_ID = "BlueShrimp.JellyTimer"  # same id as the installer shortcuts (packaging/jellytimer.iss)

EXPECTED_ASSETS = [
    ("backgrounds", "error.png"),
    ("branding", "jellytimer.png"),
    ("branding", "jellytimer.ico"),
    ("branding", "mascot-home.png"),
    ("branding", "mascot-notification.png"),
    ("branding", "tray-16.png"),
    ("branding", "tray-32.png"),
    ("icons", "check.png"),
    ("icons", "home.png"),
    ("icons", "history.png"),
    ("icons", "settings.png"),
    ("icons", "pin.png"),
    ("icons", "close.png"),
    ("icons", "minimize.png"),
    ("icons", "timers.png"),
    ("icons", "stopwatch.png"),
    ("icons", "alarms.png"),
    ("icons", "pomodoro.png"),
    ("icons", "programs.png"),
    ("icons", "sounds.png"),
    ("design", "design-tokens.json"),
    ("fonts", "chakra-petch-bold.ttf"),
    ("sounds", "soft.wav"),
    ("sounds", "bell.wav"),
    ("sounds", "aquatic.wav"),
    ("sounds", "sunrise.wav"),
    ("legal", "LICENSE.txt"),
    ("legal", "THIRD_PARTY_NOTICES.md"),
    ("legal", "ASSETS.md"),
]


def parse_args(argv: list[str] | None) -> tuple[argparse.Namespace, list[str]]:
    parser = argparse.ArgumentParser(prog="jellytimer", description="JellyTimer — timers, stopwatch, alarms, Pomodoro.")
    parser.add_argument("--version", action="store_true", help="print the version and exit")
    parser.add_argument(
        "--background", action="store_true", help="start in the notification area when enabled in settings"
    )
    parser.add_argument("--self-test", nargs="?", const="-", metavar="REPORT", help="check the installation and exit")
    parser.add_argument(
        "--api", nargs=2, metavar=("REQUEST", "RESPONSE"), help="answer one assistant request (JSON files), then exit"
    )
    return parser.parse_known_args(argv)


def self_test(report_path: str) -> int:
    """Offscreen check of the installed application: bundled files, fonts, audio probe, storage and the nine pages.

    Uses a throw-away data directory, no tray, no sound and no global hotkey.
    """
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    results: list[dict[str, object]] = []

    def check(name: str, run: Callable[[], object]) -> None:
        try:
            detail = run()
            results.append({"name": name, "ok": True, "detail": detail if isinstance(detail, str) else ""})
        except Exception as exc:  # noqa: BLE001 - the report must list every failure, whatever it is
            results.append({"name": name, "ok": False, "detail": f"{type(exc).__name__}: {exc}"})

    with tempfile.TemporaryDirectory(prefix="jellytimer-selftest-") as tmp:
        os.environ["JELLYTIMER_DATA_DIR"] = str(Path(tmp) / "data")

        def assets() -> str:
            missing = [str(Path(*p)) for p in EXPECTED_ASSETS if not asset(*p).is_file()]
            if missing:
                raise FileNotFoundError(", ".join(missing))
            return f"{len(EXPECTED_ASSETS)} files"

        check("bundled files", assets)

        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])
        from .ui.theme import load_fonts, stylesheet

        check("font", lambda: load_fonts())
        if isinstance(app, QApplication):
            app.setStyleSheet(stylesheet())

        def audio() -> str:
            import ctypes
            import wave

            from .platform.mci import MciBackend

            backend = MciBackend()
            sample = asset("sounds", "soft.wav")
            if ctypes.WinDLL("winmm").waveOutGetNumDevs() == 0:
                with wave.open(str(sample), "rb") as wav:
                    if not wav.readframes(1):
                        raise RuntimeError("Empty WAV sample")
                return "WAV verified; MCI playback probe unavailable (no output device)"
            return "MCI ready; WAV probe " + str(backend.probe(sample)) + " ms"

        check("audio probe", audio)

        def decoder() -> str:
            from .core.waveform import decoded_peaks

            # The bundled sounds are WAV: this goes through miniaudio, so a missing decoder in the build shows up here.
            values = decoded_peaks(asset("sounds", "soft.wav"), 50)
            if not values:
                raise RuntimeError("miniaudio decoder unavailable")
            return f"miniaudio, {len(values)} points"

        check("waveform decoder", decoder)

        def storage() -> str:
            from .core.clock import SystemClock
            from .models.program import default_programs
            from .services.app_service import JellyTimerService
            from .services.audio import NullBackend
            from .storage.database import Database

            folder = data_dir()
            folder.mkdir(parents=True, exist_ok=True)
            db = Database(folder / "jellytimer.db")
            service = JellyTimerService(db, SystemClock(), NullBackend(), folder)
            service.create_timer("self-test", 60, start=False)
            service.shutdown()
            db = Database(folder / "jellytimer.db")
            again = JellyTimerService(db, SystemClock(), NullBackend(), folder)
            n = len(again.programs)
            again.shutdown()
            if n < len(default_programs()):
                raise RuntimeError(f"only {n} programs after reopening")
            return f"{n} programs"

        check("storage", storage)

        def window() -> str:
            from .core.clock import SystemClock
            from .platform.autostart import Autostart, MemoryRunKey
            from .services.app_service import JellyTimerService
            from .services.audio import NullBackend
            from .storage.database import Database
            from .ui.main_window import MainWindow

            folder = data_dir() / "ui"
            folder.mkdir(parents=True, exist_ok=True)
            service = JellyTimerService(Database(folder / "jellytimer.db"), SystemClock(), NullBackend(), folder)
            win = MainWindow(service, Autostart(MemoryRunKey()), tray_wanted=False)
            win.show()
            for key in win.pages:
                win.goto(key)
                if win.pages[key].grab().isNull():
                    raise RuntimeError(f"page {key} did not render")
            n = len(win.pages)
            win.quitting = True
            service.shutdown()
            win.close()
            if n != 9:
                raise RuntimeError(f"{n} pages instead of 9")
            return "9 pages rendered"

        check("window", window)

    ok = all(r["ok"] for r in results)
    report = json.dumps({"version": __version__, "ok": ok, "checks": results}, indent=2, ensure_ascii=False)
    if report_path == "-":
        print(report)
    else:
        Path(report_path).write_text(report, encoding="utf-8")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    args, qt_args = parse_args(argv)
    if args.version:
        print(f"JellyTimer {__version__}")
        return 0
    if args.self_test is not None:
        return self_test(args.self_test)
    if args.api is not None:
        from . import agent

        return agent.run(Path(args.api[0]), Path(args.api[1]))

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from . import diagnostics
    from .core.clock import SystemClock
    from .platform.api_channel import ApiServer, api_name
    from .platform.autostart import Autostart, MemoryRunKey, WindowsRunKey
    from .platform.hotkeys import GlobalHotkeys, WindowsRegistrar
    from .platform.mci import AudioError, MciBackend
    from .platform.single_instance import InstanceServer, instance_name, send_command
    from .platform.winapi import set_app_identity
    from .platform.winevents import WinEventFilter
    from .services.api import JellyTimerApi
    from .services.app_service import JellyTimerService
    from .services.audio import AudioBackend, FakeAudioBackend, NullBackend
    from .storage.database import Database, StorageError
    from .ui.errors import show_error
    from .ui.main_window import MainWindow
    from .ui.remote_port import WindowPort
    from .ui.theme import app_icon, load_fonts, stylesheet, warm_up_glyphs
    from .ui.widgets import WheelGuard, inform

    folder = data_dir()
    name = instance_name(folder)
    if send_command(name, "background" if args.background else "show"):
        return 0  # JellyTimer is already running: it was asked to show itself

    set_app_identity(APP_ID, "JellyTimer", str(asset("branding", "icon-256.png")))  # before any window or tray icon
    app = QApplication([sys.argv[0], *qt_args])
    app.setApplicationName("JellyTimer")
    app.setOrganizationName("BlueShrimp")
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(False)  # closing the window may only hide it (tray)
    app.setWindowIcon(app_icon())
    load_fonts()
    app.setStyleSheet(stylesheet())
    app.installEventFilter(WheelGuard(app))

    try:
        folder.mkdir(parents=True, exist_ok=True)
        diagnostics.install(folder, lambda text: QTimer.singleShot(0, lambda: inform(None, "JellyTimer", text, True)))
        db = Database(folder / "jellytimer.db")
    except (StorageError, OSError) as exc:
        show_error(None, "JellyTimer", f"Impossible d'ouvrir les données de JellyTimer :\n{exc}")
        return 1
    backend: AudioBackend
    if os.environ.get("JELLYTIMER_NO_AUDIO"):  # automated end-to-end runs: sounds are recorded, nothing ever plays
        backend = FakeAudioBackend()
    else:
        try:
            backend = MciBackend()
        except (AudioError, OSError):
            backend = NullBackend()  # the app stays usable, silently; the sound pages say so

    service = JellyTimerService(db, SystemClock(), backend, folder)
    autostart = Autostart(WindowsRunKey() if sys.platform == "win32" else MemoryRunKey())
    try:
        autostart.refresh()
    except OSError:
        pass
    window = MainWindow(service, autostart)
    server = InstanceServer(name)
    if not server.listening and send_command(name, "background" if args.background else "show"):
        return 0  # another instance won the race for the name
    server.command.connect(
        lambda cmd: window.toggle_compact() if cmd == "compact" else window.show_main() if cmd == "show" else None
    )

    # The assistant channel: requests are served on this thread, by the service that runs (never a second engine).
    ApiServer(api_name(folder), JellyTimerApi(service, WindowPort(window)).handle, app)  # owned by the application

    hotkeys = GlobalHotkeys(WindowsRegistrar(), window.run_action) if sys.platform == "win32" else None
    event_filter = WinEventFilter(hotkeys.triggered if hotkeys else (lambda _id: None), service.on_resume)
    app.installNativeEventFilter(event_filter)
    if hotkeys is not None:
        window.hotkeys = hotkeys
        window.hotkey_problems = hotkeys.apply(service.settings.shortcuts)

    def on_exit() -> None:  # the session ends (Windows shutdown): no confirmation, just save
        if not window.quitting:
            if hotkeys is not None:
                hotkeys.clear()
            service.shutdown()

    app.aboutToQuit.connect(on_exit)

    settings = service.settings
    hidden = window.tray_available and args.background
    if not settings.first_run_done:
        settings.first_run_done = True
        service.save_settings()
    if not hidden:
        window.show()
    for line in service.take_startup_summary():
        window.tray_message("JellyTimer", line) if hidden else window.toast(line)
    QTimer.singleShot(1200, warm_up_glyphs)  # idle moment after the start
    code = app.exec()
    if hotkeys is not None:
        hotkeys.clear()
    return code
