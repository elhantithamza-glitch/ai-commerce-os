"""Owner-scoped, single-use PostgreSQL action approvals."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from psycopg.rows import dict_row


def payload_digest(payload: dict[str, Any]) -> str:
    """Hash canonical JSON so approval cannot be reused for altered arguments."""
    if not isinstance(payload, dict):
        raise TypeError("payload must be a dictionary")
    try:
        canonical = json.dumps(
            payload, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValueError("payload must be JSON-serializable") from exc
    return hashlib.sha256(canonical).hexdigest()


class PostgresApprovalRepository:
    """Transactional approval store; caller supplies a psycopg connection factory."""

    def __init__(self, connection_factory: Callable[[], Any]) -> None:
        self._connection_factory = connection_factory

    @staticmethod
    def _validate(owner_id: str, action_type: str) -> None:
        if not isinstance(owner_id, str) or not owner_id.strip():
            raise ValueError("owner_id must be non-empty")
        if not isinstance(action_type, str) or not action_type.strip():
            raise ValueError("action_type must be non-empty")

    def propose(
        self, owner_id: str, action_type: str, payload: dict[str, Any],
        *, ttl: timedelta = timedelta(hours=1),
    ) -> dict[str, Any]:
        self._validate(owner_id, action_type)
        if ttl.total_seconds() <= 0:
            raise ValueError("ttl must be positive")
        digest = payload_digest(payload)
        action_id = str(uuid4())
        encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False)
        with self._connection_factory() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """INSERT INTO action_approvals
                   (action_id, owner_id, action_type, payload, payload_sha256, expires_at)
                   VALUES (%s, %s, %s, %s::jsonb, %s, %s)
                   RETURNING *""",
                (action_id, owner_id, action_type, encoded, digest,
                 datetime.now(UTC) + ttl),
            )
            return dict(cur.fetchone())

    def get(self, owner_id: str, action_id: str) -> dict[str, Any] | None:
        with self._connection_factory() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT * FROM action_approvals WHERE owner_id = %s AND action_id = %s",
                (owner_id, action_id),
            )
            row = cur.fetchone()
            return dict(row) if row else None

    def list_for_owner(
        self, owner_id: str, *, limit: int = 50,
    ) -> list[dict[str, Any]]:
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        with self._connection_factory() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """SELECT * FROM action_approvals WHERE owner_id = %s
                   ORDER BY created_at DESC LIMIT %s""",
                (owner_id, limit),
            )
            return [dict(row) for row in cur.fetchall()]

    def decide(
        self, owner_id: str, action_id: str, *, approve: bool,
    ) -> bool:
        """Approve or reject a pending action once; expired proposals cannot be decided."""
        status = "approved" if approve else "rejected"
        with self._connection_factory() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """UPDATE action_approvals
                   SET status = %s, decided_at = NOW(), decided_by = %s
                   WHERE action_id = %s AND owner_id = %s
                     AND status = 'proposed' AND expires_at > NOW()
                   RETURNING action_id""",
                (status, owner_id, action_id, owner_id),
            )
            return cur.fetchone() is not None

    def consume(
        self, owner_id: str, action_id: str, action_type: str,
        payload: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Atomically consume a matching, approved action; never permits replay."""
        self._validate(owner_id, action_type)
        digest = payload_digest(payload)
        with self._connection_factory() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """UPDATE action_approvals
                   SET status = 'consumed', consumed_at = NOW()
                   WHERE action_id = %s AND owner_id = %s AND action_type = %s
                     AND payload_sha256 = %s AND status = 'approved'
                     AND expires_at > NOW()
                   RETURNING action_id, owner_id, action_type, payload,
                             payload_sha256, status, consumed_at""",
                (action_id, owner_id, action_type, digest),
            )
            row = cur.fetchone()
            return dict(row) if row else None
