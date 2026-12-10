"""Real PostgreSQL task-queue tests; skipped unless TEST_DATABASE_URL is set.

The test uses an isolated schema in a disposable CI database.
"""
# ruff: noqa: I001
from __future__ import annotations

import os
import re
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

from app.queue import JobStatus, PostgresTaskQueue


DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL is not configured")


def test_postgres_queue_persistence_retry_lease_fencing_and_owner_cancel():
    schema = "queue_test_" + uuid4().hex
    assert re.fullmatch(r"[a-z0-9_]+", schema)

    with psycopg.connect(DATABASE_URL, autocommit=True) as admin:
        admin.execute(f'CREATE SCHEMA "{schema}"')

    def connect():
        return psycopg.connect(DATABASE_URL, options=f"-c search_path={schema}")

    try:
        migration = Path("migrations/002_task_queue.sql").read_text()
        with connect() as conn:
            conn.execute(migration)

        queue = PostgresTaskQueue(connect)
        created = queue.enqueue(
            "owner-a", "research.prepare", {"query": "market"}, max_attempts=2
        )
        assert created.status is JobStatus.QUEUED
        assert queue.get(created.job_id).payload == {"query": "market"}

        first = queue.claim_next()
        assert first is not None
        assert first.status is JobStatus.RUNNING
        assert first.attempts == 1
        old_token = first.lease_token

        with connect() as conn:
            conn.execute(
                "UPDATE jobs SET locked_until = NOW() - INTERVAL '1 second' WHERE job_id = %s",
                (created.job_id,),
            )

        second = queue.claim_next()
        assert second is not None
        assert second.job_id == created.job_id
        assert second.attempts == 2
        assert second.lease_token != old_token

        with pytest.raises(PermissionError):
            queue.complete(created.job_id, old_token, {"stale": True})

        completed = queue.complete(created.job_id, second.lease_token, {"ok": True})
        assert completed.status is JobStatus.SUCCEEDED
        assert queue.get(created.job_id).result == {"ok": True}

        cancellable = queue.enqueue("owner-a", "research.prepare", {"query": "cancel"})
        assert queue.cancel(cancellable.job_id, "owner-b") is False
        assert queue.cancel(cancellable.job_id, "owner-a") is True
        assert queue.get(cancellable.job_id).status is JobStatus.CANCELLED

        terminal = queue.enqueue(
            "owner-a", "research.prepare", {"query": "fails"}, max_attempts=1
        )
        claimed = queue.claim_next()
        assert claimed is not None and claimed.job_id == terminal.job_id
        failed = queue.fail(terminal.job_id, claimed.lease_token, "expected failure")
        assert failed.status is JobStatus.FAILED
        assert [item.job_id for item in queue.list_failed_for_owner("owner-a")] == [
            terminal.job_id
        ]
        assert queue.list_failed_for_owner("owner-b") == []
        assert queue.retry_failed(terminal.job_id, "owner-b") is None
        retried = queue.retry_failed(terminal.job_id, "owner-a")
        assert retried is not None
        assert retried.status is JobStatus.QUEUED
        assert retried.attempts == 0
        assert retried.last_error is None
        assert queue.retry_failed(terminal.job_id, "owner-a") is None
        assert queue.cancel(terminal.job_id, "owner-a") is True

        unsupported = queue.enqueue("owner-a", "other.task", {"safe": True}, max_attempts=1)
        unsupported_claim = queue.claim_next()
        assert unsupported_claim is not None and unsupported_claim.job_id == unsupported.job_id
        queue.fail(unsupported.job_id, unsupported_claim.lease_token, "unsupported")
        assert queue.retry_failed(unsupported.job_id, "owner-a") is None
    finally:
        with psycopg.connect(DATABASE_URL, autocommit=True) as admin:
            admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
