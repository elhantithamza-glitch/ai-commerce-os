"""SQLite task queue with atomic claims, leases, retries, and stale-worker protection."""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any
from uuid import uuid4


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class JobRecord:
    job_id: str
    user_id: str
    task_type: str
    payload: dict[str, Any]
    status: JobStatus
    attempts: int
    max_attempts: int
    available_at: datetime
    created_at: datetime
    updated_at: datetime
    locked_until: datetime | None = None
    lease_token: str | None = None
    result: dict[str, Any] | None = None
    last_error: str | None = None


class SQLiteTaskQueue:
    """Durable queue; workers must present the current lease token to finish a job."""

    def __init__(self, database: str | Path) -> None:
        self.database = str(database)
        if self.database != ":memory:":
            Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute(
                """CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, task_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL, status TEXT NOT NULL, attempts INTEGER NOT NULL,
                    max_attempts INTEGER NOT NULL, available_at TEXT NOT NULL,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, locked_until TEXT,
                    lease_token TEXT, result_json TEXT, last_error TEXT
                )"""
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_ready ON jobs(status, available_at, created_at)")

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.database, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 10000")
        return conn

    @staticmethod
    def _now() -> datetime:
        return datetime.now(UTC)

    def enqueue(self, user_id: str, task_type: str, payload: dict[str, Any], *,
                max_attempts: int = 3, delay: timedelta = timedelta(0)) -> JobRecord:
        if not user_id.strip() or not task_type.strip():
            raise ValueError("user_id and task_type must be non-empty")
        if not isinstance(payload, dict):
            raise ValueError("payload must be a dictionary")
        if not 1 <= max_attempts <= 20:
            raise ValueError("max_attempts must be between 1 and 20")
        if delay.total_seconds() < 0:
            raise ValueError("delay cannot be negative")
        try:
            payload_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("payload must be JSON-serializable") from exc
        now, job_id = self._now(), str(uuid4())
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO jobs (job_id,user_id,task_type,payload_json,status,attempts,
                   max_attempts,available_at,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (job_id, user_id, task_type, payload_json, JobStatus.QUEUED.value, 0,
                 max_attempts, (now + delay).isoformat(), now.isoformat(), now.isoformat()),
            )
            row = conn.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        return self._record(row)

    def get(self, job_id: str) -> JobRecord | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        return self._record(row) if row else None

    def claim_next(self, *, lease: timedelta = timedelta(minutes=2)) -> JobRecord | None:
        if lease.total_seconds() <= 0:
            raise ValueError("lease must be positive")
        now, token = self._now(), str(uuid4())
        now_text = now.isoformat()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """UPDATE jobs SET status=?, lease_token=NULL, locked_until=NULL,
                   last_error=COALESCE(last_error, 'Worker lease expired'), updated_at=?
                   WHERE status=? AND locked_until <= ? AND attempts >= max_attempts""",
                (JobStatus.FAILED.value, now_text, JobStatus.RUNNING.value, now_text),
            )
            conn.execute(
                """UPDATE jobs SET status=?, lease_token=NULL, locked_until=NULL,
                   available_at=?, updated_at=? WHERE status=? AND locked_until <= ?
                   AND attempts < max_attempts""",
                (JobStatus.QUEUED.value, now_text, now_text, JobStatus.RUNNING.value, now_text),
            )
            row = conn.execute(
                "SELECT job_id FROM jobs WHERE status=? AND available_at <= ? ORDER BY available_at, created_at LIMIT 1",
                (JobStatus.QUEUED.value, now_text),
            ).fetchone()
            if row is None:
                conn.commit()
                return None
            conn.execute(
                """UPDATE jobs SET status=?, attempts=attempts+1, lease_token=?,
                   locked_until=?, updated_at=? WHERE job_id=? AND status=?""",
                (JobStatus.RUNNING.value, token, (now + lease).isoformat(), now_text,
                 row["job_id"], JobStatus.QUEUED.value),
            )
            claimed = conn.execute("SELECT * FROM jobs WHERE job_id=?", (row["job_id"],)).fetchone()
            conn.commit()
            return self._record(claimed)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def complete(self, job_id: str, lease_token: str, result: dict[str, Any]) -> JobRecord:
        if not isinstance(result, dict):
            raise ValueError("result must be a dictionary")
        try:
            encoded = json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("result must be JSON-serializable") from exc
        now = self._now().isoformat()
        with self._connect() as conn:
            cursor = conn.execute(
                """UPDATE jobs SET status=?, result_json=?, lease_token=NULL, locked_until=NULL,
                   updated_at=? WHERE job_id=? AND status=? AND lease_token=?""",
                (JobStatus.SUCCEEDED.value, encoded, now, job_id, JobStatus.RUNNING.value, lease_token),
            )
            if cursor.rowcount != 1:
                raise PermissionError("Job is not running under this lease")
            row = conn.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        return self._record(row)

    def fail(self, job_id: str, lease_token: str, error: str, *,
             retry_delay: timedelta = timedelta(seconds=5)) -> JobRecord:
        if not error.strip():
            raise ValueError("error must be non-empty")
        if retry_delay.total_seconds() < 0:
            raise ValueError("retry_delay cannot be negative")
        now = self._now()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT attempts,max_attempts FROM jobs WHERE job_id=? AND status=? AND lease_token=?",
                (job_id, JobStatus.RUNNING.value, lease_token),
            ).fetchone()
            if row is None:
                raise PermissionError("Job is not running under this lease")
            retry = row["attempts"] < row["max_attempts"]
            status = JobStatus.QUEUED if retry else JobStatus.FAILED
            available = now + retry_delay if retry else now
            conn.execute(
                """UPDATE jobs SET status=?, last_error=?, available_at=?, lease_token=NULL,
                   locked_until=NULL, updated_at=? WHERE job_id=?""",
                (status.value, error[:2000], available.isoformat(), now.isoformat(), job_id),
            )
            updated = conn.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        return self._record(updated)

    def cancel(self, job_id: str, user_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE jobs SET status=?, updated_at=? WHERE job_id=? AND user_id=? AND status=?",
                (JobStatus.CANCELLED.value, self._now().isoformat(), job_id, user_id, JobStatus.QUEUED.value),
            )
        return cursor.rowcount == 1

    @staticmethod
    def _record(row: sqlite3.Row) -> JobRecord:
        return JobRecord(
            job_id=row["job_id"], user_id=row["user_id"], task_type=row["task_type"],
            payload=json.loads(row["payload_json"]), status=JobStatus(row["status"]),
            attempts=row["attempts"], max_attempts=row["max_attempts"],
            available_at=datetime.fromisoformat(row["available_at"]),
            created_at=datetime.fromisoformat(row["created_at"]), updated_at=datetime.fromisoformat(row["updated_at"]),
            locked_until=datetime.fromisoformat(row["locked_until"]) if row["locked_until"] else None,
            lease_token=row["lease_token"], result=json.loads(row["result_json"]) if row["result_json"] else None,
            last_error=row["last_error"],
        )
