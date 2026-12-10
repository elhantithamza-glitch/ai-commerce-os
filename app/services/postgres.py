"""PostgreSQL persistence adapter for normalized commerce records."""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from app.connectors.types import StoreRecord


class PostgresSyncRepository:
    """Persist normalized records using a caller-supplied psycopg connection factory.

    The caller owns connection pooling and must apply migrations/001_initial.sql first.
    """

    def __init__(self, connection_factory: Callable[[], Any]) -> None:
        self._connection_factory = connection_factory

    def upsert_records(self, account_id: str, records: list[StoreRecord]) -> int:
        if not account_id or not account_id.strip():
            raise ValueError("account_id is required")
        if not records:
            return 0
        rows = []
        for record in records:
            if not record.external_id:
                raise ValueError("external record ID is required")
            if record.record_type not in {"product", "order", "sale"}:
                raise ValueError("unsupported commerce record type")
            rows.append((
                account_id,
                record.platform,
                record.record_type,
                record.external_id,
                json.dumps(record.data, separators=(",", ":"), ensure_ascii=False),
            ))
        statement = """
            INSERT INTO commerce_records
                (account_id, platform, record_type, external_id, payload, synced_at)
            VALUES (%s, %s, %s, %s, %s::jsonb, NOW())
            ON CONFLICT (account_id, record_type, external_id)
            DO UPDATE SET
                platform = EXCLUDED.platform,
                payload = EXCLUDED.payload,
                synced_at = NOW()
        """
        with self._connection_factory() as connection:
            with connection.cursor() as cursor:
                cursor.executemany(statement, rows)
        return len(rows)
