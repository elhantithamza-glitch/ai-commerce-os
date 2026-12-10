# ruff: noqa: I001
"""Real PostgreSQL approval lifecycle tests; skipped unless TEST_DATABASE_URL is set."""
from __future__ import annotations

import os
import re
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

from app.approvals.postgres import PostgresApprovalRepository


DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL is not configured")


def test_postgres_approval_lifecycle_and_owner_payload_fencing():
    schema = "approval_test_" + uuid4().hex
    assert re.fullmatch(r"[a-z0-9_]+", schema)

    with psycopg.connect(DATABASE_URL, autocommit=True) as admin:
        admin.execute(f'CREATE SCHEMA "{schema}"')

    def connect():
        return psycopg.connect(DATABASE_URL, options=f"-c search_path={schema}")

    try:
        with connect() as conn:
            conn.execute(Path("migrations/003_action_approvals.sql").read_text())
            conn.execute(Path("migrations/004_approval_events.sql").read_text())

        repository = PostgresApprovalRepository(connect)
        proposal = repository.propose(
            "owner-a", "store.publish", {"listing_id": "listing-1"}
        )
        action_id = proposal["action_id"]

        assert repository.get("owner-b", action_id) is None
        assert repository.decide("owner-b", action_id, approve=True) is False
        assert repository.decide("owner-a", action_id, approve=True) is True
        assert repository.decide("owner-a", action_id, approve=True) is False

        assert repository.consume(
            "owner-b", action_id, "store.publish", {"listing_id": "listing-1"}
        ) is None
        assert repository.consume(
            "owner-a", action_id, "store.delete", {"listing_id": "listing-1"}
        ) is None
        assert repository.consume(
            "owner-a", action_id, "store.publish", {"listing_id": "listing-2"}
        ) is None

        consumed = repository.consume(
            "owner-a", action_id, "store.publish", {"listing_id": "listing-1"}
        )
        assert consumed is not None
        assert consumed["status"] == "consumed"
        assert repository.consume(
            "owner-a", action_id, "store.publish", {"listing_id": "listing-1"}
        ) is None

        events = repository.events_for_owner("owner-a")
        assert [event["event_type"] for event in reversed(events)] == [
            "proposed", "approved", "consumed"
        ]
        assert repository.events_for_owner("owner-b") == []
    finally:
        with psycopg.connect(DATABASE_URL, autocommit=True) as admin:
            admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
