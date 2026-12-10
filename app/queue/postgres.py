"""PostgreSQL task queue for concurrent workers using row locks and fenced leases."""
from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from psycopg.rows import dict_row

from app.queue.store import JobRecord, JobStatus


class PostgresTaskQueue:
    """Distributed queue; every worker mutation must present its current lease token."""

    def __init__(self, connection_factory: Callable[[], Any]) -> None:
        self._connection_factory = connection_factory

    @staticmethod
    def _now() -> datetime:
        return datetime.now(UTC)

    @staticmethod
    def _record(row: Any) -> JobRecord:
        return JobRecord(
            job_id=row["job_id"],
            user_id=row["user_id"],
            task_type=row["task_type"],
            payload=(
                row["payload"]
                if isinstance(row["payload"], dict)
                else json.loads(row["payload"])
            ),
            status=JobStatus(row["status"]),
            attempts=row["attempts"],
            max_attempts=row["max_attempts"],
            available_at=row["available_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            locked_until=row["locked_until"],
            lease_token=row["lease_token"],
            result=(
                row["result"]
                if isinstance(row["result"], dict) or row["result"] is None
                else json.loads(row["result"])
            ),
            last_error=row["last_error"],
        )

    def enqueue(
        self,
        user_id: str,
        task_type: str,
        payload: dict[str, Any],
        *,
        max_attempts: int = 3,
        delay: timedelta = timedelta(0),
    ) -> JobRecord:
        if not user_id.strip() or not task_type.strip():
            raise ValueError("user_id and task_type must be non-empty")
        if not isinstance(payload, dict):
            raise TypeError("payload must be a dictionary")
        if not 1 <= max_attempts <= 20:
            raise ValueError("max_attempts must be between 1 and 20")
        if delay.total_seconds() < 0:
            raise ValueError("delay cannot be negative")
        try:
            json.dumps(payload, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("payload must be JSON-serializable") from exc
        now = self._now()
        job_id = str(uuid4())
        query = """
            INSERT INTO jobs
                (job_id, user_id, task_type, payload, status, attempts, max_attempts,
                 available_at, created_at, updated_at)
            VALUES (%s, %s, %s, %s::jsonb, 'queued', 0, %s, %s, %s, %s)
            RETURNING *
        """
        with self._connection_factory() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(query, (
                job_id, user_id, task_type, json.dumps(payload), max_attempts,
                now + delay, now, now,
            ))
            row = cursor.fetchone()
        return self._record(row)

    def get(self, job_id: str) -> JobRecord | None:
        with self._connection_factory() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute("SELECT * FROM jobs WHERE job_id = %s", (job_id,))
            row = cursor.fetchone()
        return self._record(row) if row else None

    def claim_next(self, *, lease: timedelta = timedelta(minutes=2)) -> JobRecord | None:
        if lease.total_seconds() <= 0:
            raise ValueError("lease must be positive")
        now = self._now()
        token = str(uuid4())
        with self._connection_factory() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                UPDATE jobs
                   SET status = 'failed', lease_token = NULL, locked_until = NULL,
                       last_error = COALESCE(last_error, 'Worker lease expired'), updated_at = %s
                 WHERE status = 'running' AND locked_until <= %s
                   AND attempts >= max_attempts
                """,
                (now, now),
            )
            cursor.execute(
                """
                WITH candidate AS (
                    SELECT job_id
                      FROM jobs
                     WHERE (status = 'queued' AND available_at <= %s)
                        OR (status = 'running' AND locked_until <= %s
                            AND attempts < max_attempts)
                     ORDER BY available_at, created_at
                     LIMIT 1
                     FOR UPDATE SKIP LOCKED
                )
                UPDATE jobs AS job
                   SET status = 'running',
                       attempts = job.attempts + 1,
                       lease_token = %s,
                       locked_until = %s,
                       updated_at = %s
                  FROM candidate
                 WHERE job.job_id = candidate.job_id
                RETURNING job.*
                """,
                (now, now, token, now + lease, now),
            )
            row = cursor.fetchone()
        return self._record(row) if row else None

    def extend_lease(
        self, job_id: str, lease_token: str, *, lease: timedelta = timedelta(minutes=2)
    ) -> JobRecord:
        if lease.total_seconds() <= 0:
            raise ValueError("lease must be positive")
        now = self._now()
        with self._connection_factory() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                UPDATE jobs SET locked_until = %s, updated_at = %s
                 WHERE job_id = %s AND status = 'running'
                   AND lease_token = %s AND locked_until > %s
                RETURNING *
                """,
                (now + lease, now, job_id, lease_token, now),
            )
            row = cursor.fetchone()
        if row is None:
            raise PermissionError("Job is not running under this active lease")
        return self._record(row)

    def complete(self, job_id: str, lease_token: str, result: dict[str, Any]) -> JobRecord:
        if not isinstance(result, dict):
            raise TypeError("result must be a dictionary")
        try:
            encoded = json.dumps(result, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("result must be JSON-serializable") from exc
        now = self._now()
        with self._connection_factory() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                UPDATE jobs SET status = 'succeeded', result = %s::jsonb,
                    lease_token = NULL, locked_until = NULL, updated_at = %s
                 WHERE job_id = %s AND status = 'running' AND lease_token = %s
                   AND locked_until > %s
                RETURNING *
                """,
                (encoded, now, job_id, lease_token, now),
            )
            row = cursor.fetchone()
        if row is None:
            raise PermissionError("Job is not running under this active lease")
        return self._record(row)

    def fail(
        self,
        job_id: str,
        lease_token: str,
        error: str,
        *,
        retry_delay: timedelta = timedelta(seconds=5),
    ) -> JobRecord:
        if not error.strip():
            raise ValueError("error must be non-empty")
        if retry_delay.total_seconds() < 0:
            raise ValueError("retry_delay cannot be negative")
        now = self._now()
        with self._connection_factory() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                UPDATE jobs
                   SET status = CASE WHEN attempts < max_attempts THEN 'queued' ELSE 'failed' END,
                       last_error = %s,
                       available_at = CASE WHEN attempts < max_attempts
                                           THEN %s ELSE available_at END,
                       lease_token = NULL, locked_until = NULL, updated_at = %s
                 WHERE job_id = %s AND status = 'running' AND lease_token = %s
                   AND locked_until > %s
                RETURNING *
                """,
                (error[:2000], now + retry_delay, now, job_id, lease_token, now),
            )
            row = cursor.fetchone()
        if row is None:
            raise PermissionError("Job is not running under this active lease")
        return self._record(row)

    def list_failed_for_owner(self, user_id: str, *, limit: int = 100) -> list[JobRecord]:
        """List terminal failed jobs for an owner (dead-letter view)."""
        if not user_id.strip():
            raise ValueError("user_id must be non-empty")
        if not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        with self._connection_factory() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """SELECT * FROM jobs
                   WHERE user_id = %s AND status = 'failed'
                   ORDER BY updated_at DESC, created_at DESC
                   LIMIT %s""",
                (user_id, limit),
            )
            rows = cursor.fetchall()
        return [self._record(row) for row in rows]

    def retry_failed(self, job_id: str, user_id: str) -> JobRecord | None:
        """Requeue only failed, read-only research jobs owned by the caller."""
        if not user_id.strip():
            raise ValueError("user_id must be non-empty")
        now = self._now()
        with self._connection_factory() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                UPDATE jobs
                   SET status = 'queued', attempts = 0, available_at = %s,
                       lease_token = NULL, locked_until = NULL, result = NULL,
                       last_error = NULL, updated_at = %s
                 WHERE job_id = %s AND user_id = %s
                   AND status = 'failed' AND task_type = 'research.prepare'
                RETURNING *
                """,
                (now, now, job_id, user_id),
            )
            row = cursor.fetchone()
        return self._record(row) if row else None

    def cancel(self, job_id: str, user_id: str) -> bool:
        with self._connection_factory() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                UPDATE jobs SET status = 'cancelled', updated_at = %s
                 WHERE job_id = %s AND user_id = %s AND status = 'queued'
                """,
                (self._now(), job_id, user_id),
            )
            return cursor.rowcount == 1
