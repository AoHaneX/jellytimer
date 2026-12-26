"""SQLite storage: JSON rows for entities, typed columns for the history, key/value for the rest.

A damaged database file is never deleted: it is renamed ``*.corrupt-<date>`` and a fresh one is created.
A database written by a newer version is left untouched and reported (StorageError).
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from ..models.history import HistoryEntry

SCHEMA_VERSION = 1
ENTITY_TABLES = ("alarms", "programs", "sounds")


class StorageError(RuntimeError):
    """The database cannot be used (e.g. it was written by a newer version)."""


def _check_table(table: str) -> None:
    """Table names are interpolated into SQL: only the known entity tables are accepted."""
    if table not in ENTITY_TABLES:
        raise ValueError(f"unknown table: {table}")


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.recovered_from: Path | None = None
        self.warnings: list[str] = []
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._conn = self._open()
        except sqlite3.OperationalError as exc:
            # Locked by another program, read-only, unreadable folder: the file itself is not damaged, so it is left
            # alone (sqlite3 reports real corruption as a plain DatabaseError, handled below).
            raise StorageError(f"Impossible d'ouvrir la base de données ({exc}). Elle n'a pas été modifiée.") from exc
        except sqlite3.DatabaseError:
            self._conn = self._quarantine_and_reopen()

    # --- opening -------------------------------------------------------------------------------------------
    def _open(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, isolation_level=None)
        try:
            if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("integrity check failed")
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                conn.close()
                raise StorageError(f"The data in {self.path} was written by a newer JellyTimer (schema {version}).")
            self._create_schema(conn)
        except sqlite3.DatabaseError:
            conn.close()
            raise
        return conn

    def _quarantine_and_reopen(self) -> sqlite3.Connection:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = self.path.with_name(f"{self.path.name}.corrupt-{stamp}")
        self.path.replace(target)
        self.recovered_from = target
        return self._open()

    @staticmethod
    def _create_schema(conn: sqlite3.Connection) -> None:
        for table in ENTITY_TABLES:
            conn.execute(
                f"CREATE TABLE IF NOT EXISTS {table} (id TEXT PRIMARY KEY, position INTEGER NOT NULL DEFAULT 0, "
                "data TEXT NOT NULL)"
            )
        conn.execute("CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL, "
            "kind TEXT NOT NULL, name TEXT NOT NULL, planned_s INTEGER NOT NULL, actual_s INTEGER NOT NULL, "
            "status TEXT NOT NULL, focus_s INTEGER NOT NULL DEFAULT 0, program_id TEXT NOT NULL DEFAULT '', "
            "goal TEXT NOT NULL DEFAULT '')"
        )
        conn.execute("CREATE INDEX IF NOT EXISTS history_started ON history(started_at)")
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def close(self) -> None:
        self._conn.close()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        self._conn.execute("BEGIN")
        try:
            yield
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise
        self._conn.execute("COMMIT")

    # --- key / value ---------------------------------------------------------------------------------------
    def kv_get(self, key: str, default: Any = None) -> Any:
        row = self._conn.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row[0])
        except json.JSONDecodeError:
            self.warnings.append(f"Valeur illisible ignorée : {key}")
            return default

    def kv_set(self, key: str, value: Any) -> None:
        self._conn.execute(
            "INSERT INTO kv(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )

    # --- entities ------------------------------------------------------------------------------------------
    def rows(self, table: str) -> list[dict[str, Any]]:
        """All rows of an entity table, in order; undecodable rows are skipped and reported in ``warnings``."""
        _check_table(table)
        out: list[dict[str, Any]] = []
        for row_id, data in self._conn.execute(f"SELECT id, data FROM {table} ORDER BY position, rowid"):  # nosec B608
            try:
                decoded = json.loads(data)
            except json.JSONDecodeError:
                self.warnings.append(f"{table}: ligne {row_id} illisible, ignorée")
                continue
            if isinstance(decoded, dict):
                out.append(decoded)
        return out

    def put(self, table: str, row_id: str, data: dict[str, Any], position: int = 0) -> None:
        _check_table(table)
        self._conn.execute(
            f"INSERT INTO {table}(id, position, data) VALUES(?, ?, ?) "  # nosec B608
            "ON CONFLICT(id) DO UPDATE SET position = excluded.position, data = excluded.data",
            (row_id, position, json.dumps(data, ensure_ascii=False)),
        )

    def delete(self, table: str, row_id: str) -> None:
        _check_table(table)
        self._conn.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))  # nosec B608

    def clear(self, table: str) -> None:
        _check_table(table)
        self._conn.execute(f"DELETE FROM {table}")  # nosec B608

    # --- history -------------------------------------------------------------------------------------------
    def history_add(self, entry: HistoryEntry) -> int:
        cursor = self._conn.execute(
            "INSERT INTO history(started_at, kind, name, planned_s, actual_s, status, focus_s, program_id, goal) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                entry.started_at.isoformat(timespec="seconds"),
                entry.kind,
                entry.name,
                entry.planned_s,
                entry.actual_s,
                entry.status,
                entry.focus_s,
                entry.program_id,
                entry.goal,
            ),
        )
        entry.id = int(cursor.lastrowid or 0)
        return entry.id

    def history_query(
        self,
        kind: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        text: str = "",
        limit: int = 5000,
    ) -> list[HistoryEntry]:
        clauses, params = [], []
        if kind:
            clauses.append("kind = ?")
            params.append(kind)
        if since:
            clauses.append("started_at >= ?")
            params.append(since.isoformat(timespec="seconds"))
        if until:
            clauses.append("started_at <= ?")
            params.append(until.isoformat(timespec="seconds"))
        if text:
            clauses.append("name LIKE ? ESCAPE '\\'")
            escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            params.append(f"%{escaped}%")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = (
            "SELECT id, started_at, kind, name, planned_s, actual_s, status, focus_s, program_id, goal "  # nosec B608
            f"FROM history {where} ORDER BY started_at DESC, id DESC LIMIT ?"
        )
        out = []
        for row in self._conn.execute(sql, (*params, limit)):
            try:
                started = datetime.fromisoformat(row[1])
            except ValueError:
                continue
            out.append(HistoryEntry(row[2], row[3], row[4], row[5], row[6], started, row[7], row[8], row[9], row[0]))
        return out

    def history_delete(self, ids: list[int]) -> None:
        self._conn.executemany("DELETE FROM history WHERE id = ?", [(i,) for i in ids])

    def history_clear(self) -> None:
        self._conn.execute("DELETE FROM history")
