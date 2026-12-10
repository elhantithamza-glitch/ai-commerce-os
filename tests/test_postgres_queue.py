from datetime import UTC, datetime, timedelta

import pytest

from app.queue import JobStatus, PostgresTaskQueue


class FakeCursor:
    def __init__(self, row=None):
        self.row = row
        self.queries = []
        self.rowcount = 1

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def execute(self, query, params=None):
        self.queries.append((query, params))

    def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, cursor):
        self.fake_cursor = cursor

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def cursor(self, **_kwargs):
        return self.fake_cursor


def make_row():
    now = datetime.now(UTC)
    return {
        "job_id": "job-1",
        "user_id": "owner-1",
        "task_type": "sync",
        "payload": {"account_id": "acct-1"},
        "status": "running",
        "attempts": 1,
        "max_attempts": 3,
        "available_at": now,
        "created_at": now,
        "updated_at": now,
        "locked_until": now + timedelta(minutes=2),
        "lease_token": "lease-1",
        "result": None,
        "last_error": None,
    }


def test_claim_uses_skip_locked_and_returns_leased_job():
    cursor = FakeCursor(make_row())
    queue = PostgresTaskQueue(lambda: FakeConnection(cursor))

    job = queue.claim_next()

    assert job.job_id == "job-1"
    assert job.status is JobStatus.RUNNING
    assert job.lease_token == "lease-1"
    assert len(cursor.queries) == 2
    assert "FOR UPDATE SKIP LOCKED" in cursor.queries[1][0]
    assert "attempts < max_attempts" in cursor.queries[1][0]


def test_claim_returns_none_when_queue_is_empty():
    cursor = FakeCursor(None)
    queue = PostgresTaskQueue(lambda: FakeConnection(cursor))

    assert queue.claim_next() is None


def test_invalid_lease_is_rejected_before_database_access():
    queue = PostgresTaskQueue(lambda: pytest.fail("database should not be accessed"))

    with pytest.raises(ValueError, match="lease must be positive"):
        queue.claim_next(lease=timedelta(0))
