"""The local channel between ReefKit Tools and the running JellyTimer: one JSON line in, one JSON line out.

The server lives in the application (it handles each request on the Qt thread that owns the service, so there is
never a second engine and no locking). The client is what ``JellyTimer.exe --api`` uses. Only the Windows account that
runs JellyTimer can connect.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from .single_instance import instance_name

log = logging.getLogger(__name__)
MAX_MESSAGE = 2_000_000  # bytes; an imported sound is a path, never its content
IDLE_MS = 15_000  # a client that stays silent this long is dropped


class ChannelError(Exception):
    """The application did not answer (or answered something unreadable)."""


def api_name(data_dir: Path) -> str:
    """Per data directory, like the instance name: an isolated profile never reaches the real one."""
    return instance_name(data_dir) + ".api"


class ApiServer(QObject):
    def __init__(
        self, name: str, handler: Callable[[dict[str, Any]], dict[str, Any]], parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self._handler = handler
        self._buffers: dict[QLocalSocket, bytearray] = {}
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        QLocalServer.removeServer(name)  # a stale socket from a crashed run
        self.listening = self._server.listen(name)
        self._server.newConnection.connect(self._accept)

    def _accept(self) -> None:
        while (socket := self._server.nextPendingConnection()) is not None:
            self._buffers[socket] = bytearray()
            socket.readyRead.connect(lambda s=socket: self._read(s))
            socket.disconnected.connect(lambda s=socket: self._drop(s))
            QTimer.singleShot(IDLE_MS, lambda s=socket: self._expire(s))

    def _drop(self, socket: QLocalSocket) -> None:
        self._buffers.pop(socket, None)
        socket.deleteLater()

    def _expire(self, socket: QLocalSocket) -> None:
        if socket in self._buffers:
            socket.abort()

    def _read(self, socket: QLocalSocket) -> None:
        buffer = self._buffers.get(socket)
        if buffer is None:
            return
        buffer += bytes(socket.readAll().data())
        if len(buffer) > MAX_MESSAGE:
            self._reply(socket, {"ok": False, "error": {"code": "too_large", "message": "Request too large."}})
        elif b"\n" in buffer:
            self._buffers[socket] = bytearray()  # one request per connection
            self._reply(socket, self._answer(bytes(buffer)))

    def _answer(self, raw: bytes) -> dict[str, Any]:
        try:
            message = json.loads(raw.decode("utf-8"))
            if not isinstance(message, dict):
                raise ValueError("object expected")
        except ValueError:
            return {"ok": False, "error": {"code": "invalid_input", "message": "Unreadable request."}}
        try:
            return self._handler(message)
        except Exception:  # noqa: BLE001 - the handler already answers its own errors; this is the last net
            log.exception("The assistant channel handler failed")
            return {"ok": False, "error": {"code": "internal", "message": "Unexpected error; see jellytimer.log."}}

    def _reply(self, socket: QLocalSocket, answer: dict[str, Any]) -> None:
        socket.write(json.dumps(answer, ensure_ascii=False).encode("utf-8") + b"\n")
        socket.flush()
        socket.disconnectFromServer()


def call(name: str, message: dict[str, Any], timeout_s: float = 30.0) -> dict[str, Any] | None:
    """Send one request to the running application. ``None`` when nobody listens; ``ChannelError`` on no answer."""
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(1500):
        return None
    deadline = time.monotonic() + timeout_s
    socket.write(json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n")
    socket.waitForBytesWritten(5000)  # like the instance channel: a failed write shows as a closed socket below
    received = bytearray()
    while True:
        received += bytes(socket.readAll().data())  # what arrived while the request was written counts too
        if b"\n" in received or socket.state() == QLocalSocket.LocalSocketState.UnconnectedState:
            break
        left = deadline - time.monotonic()
        if left <= 0:
            raise ChannelError(f"No answer within {timeout_s:g} s.")
        if len(received) > MAX_MESSAGE * 10:
            raise ChannelError("The answer is too large.")
        socket.waitForReadyRead(int(left * 1000))
    socket.disconnectFromServer()
    try:
        answer = json.loads(bytes(received).decode("utf-8"))
    except ValueError as exc:
        raise ChannelError("Unreadable answer.") from exc
    if not isinstance(answer, dict):
        raise ChannelError("Unreadable answer.")
    return answer
