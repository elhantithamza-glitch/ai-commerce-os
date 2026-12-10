"""SQLite-backed memory store with explicit, user-scoped writes.

This module never scrapes conversations or stores credentials automatically. Callers
must decide what is appropriate to remember and provide a user_id and namespace.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class MemoryRecord:
    user_id: str
    namespace: str
    key: str
    value: Any
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None = None


class SQLiteMemoryStore:
    """A small durable store; one database can safely serve multiple user IDs."""

    def __init__(self, database: str | Path) -> None:
        self.database = str(database)
        if self.database != ":memory:":
            Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute(
                """CREATE TABLE IF NOT EXISTS memories (
                    user_id TEXT NOT NULL,
                    namespace TEXT NOT NULL,
                    memory_key TEXT NOT NULL,
                    value_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    expires_at TEXT,
                    PRIMARY KEY (user_id, namespace, memory_key)
                )"""
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_memories_user_namespace "
                "ON memories(user_id, namespace, updated_at DESC)"
            )

    @staticmethod
    def _validate_scope(user_id: str, namespace: str, key: str) -> None:
        if not user_id.strip() or not namespace.strip() or not key.strip():
            raise ValueError("user_id, namespace, and key must be non-empty")

    def set(
        self,
        user_id: str,
        namespace: str,
        key: str,
        value: Any,
        *,
        ttl: timedelta | None = None,
    ) -> MemoryRecord:
        self._validate_scope(user_id, namespace, key)
        if ttl is not None and ttl.total_seconds() <= 0:
            raise ValueError("ttl must be positive")
        try:
            encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("memory value must be JSON-serializable") from exc
        now = datetime.now(UTC)
        expires = now + ttl if ttl else None
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO memories
                   (user_id, namespace, memory_key, value_json, created_at, updated_at, expires_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(user_id, namespace, memory_key) DO UPDATE SET
                     value_json=excluded.value_json,
                     updated_at=excluded.updated_at,
                     expires_at=excluded.expires_at""",
                (user_id, namespace, key, encoded, now.isoformat(), now.isoformat(),
                 expires.isoformat() if expires else None),
            )
            row = connection.execute(
                """SELECT * FROM memories
                   WHERE user_id=? AND namespace=? AND memory_key=?""",
                (user_id, namespace, key),
            ).fetchone()
        return self._to_record(row)

    def get(self, user_id: str, namespace: str, key: str) -> MemoryRecord | None:
        self._validate_scope(user_id, namespace, key)
        with self._connect() as connection:
            row = connection.execute(
                """SELECT * FROM memories
                   WHERE user_id=? AND namespace=? AND memory_key=?""",
                (user_id, namespace, key),
            ).fetchone()
            if row is None:
                return None
            if row["expires_at"] and datetime.fromisoformat(row["expires_at"]) <= datetime.now(UTC):
                connection.execute(
                    "DELETE FROM memories WHERE user_id=? AND namespace=? AND memory_key=?",
                    (user_id, namespace, key),
                )
                return None
        return self._to_record(row)

    def list(
        self, user_id: str, namespace: str, *, limit: int = 100
    ) -> list[MemoryRecord]:
        if not user_id.strip() or not namespace.strip():
            raise ValueError("user_id and namespace must be non-empty")
        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        now = datetime.now(UTC).isoformat()
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM memories WHERE user_id=? AND namespace=? "
                "AND expires_at IS NOT NULL AND expires_at <= ?",
                (user_id, namespace, now),
            )
            rows = connection.execute(
                """SELECT * FROM memories WHERE user_id=? AND namespace=?
                   ORDER BY updated_at DESC LIMIT ?""",
                (user_id, namespace, limit),
            ).fetchall()
        return [self._to_record(row) for row in rows]

    def delete(self, user_id: str, namespace: str, key: str) -> bool:
        self._validate_scope(user_id, namespace, key)
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM memories WHERE user_id=? AND namespace=? AND memory_key=?",
                (user_id, namespace, key),
            )
        return cursor.rowcount > 0

    @staticmethod
    def _to_record(row: sqlite3.Row) -> MemoryRecord:
        return MemoryRecord(
            user_id=row["user_id"],
            namespace=row["namespace"],
            key=row["memory_key"],
            value=json.loads(row["value_json"]),
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            expires_at=datetime.fromisoformat(row["expires_at"]) if row["expires_at"] else None,
        )
