from datetime import timedelta
import time

import pytest

from app.queue import JobStatus, SQLiteTaskQueue


def test_enqueue_claim_and_complete(tmp_path):
    queue = SQLiteTaskQueue(tmp_path / "queue.sqlite3")
    queued = queue.enqueue("user-a", "research", {"query": "market"})
    assert queued.status is JobStatus.QUEUED
    claimed = queue.claim_next()
    assert claimed.job_id == queued.job_id
    assert claimed.status is JobStatus.RUNNING and claimed.attempts == 1
    done = queue.complete(claimed.job_id, claimed.lease_token, {"ok": True})
    assert done.status is JobStatus.SUCCEEDED and done.result == {"ok": True}
    assert queue.claim_next() is None


def test_retry_then_terminal_failure(tmp_path):
    queue = SQLiteTaskQueue(tmp_path / "queue.sqlite3")
    queue.enqueue("owner", "sync", {}, max_attempts=2)
    first = queue.claim_next()
    retry = queue.fail(first.job_id, first.lease_token, "temporary", retry_delay=timedelta(0))
    assert retry.status is JobStatus.QUEUED
    second = queue.claim_next()
    failed = queue.fail(second.job_id, second.lease_token, "permanent")
    assert failed.status is JobStatus.FAILED and failed.attempts == 2


def test_expired_lease_fences_stale_worker(tmp_path):
    queue = SQLiteTaskQueue(tmp_path / "queue.sqlite3")
    job = queue.enqueue("owner", "work", {})
    old = queue.claim_next(lease=timedelta(milliseconds=1))
    time.sleep(0.01)
    new = queue.claim_next()
    assert new.job_id == job.job_id and new.lease_token != old.lease_token
    with pytest.raises(PermissionError):
        queue.complete(old.job_id, old.lease_token, {"stale": True})
    assert queue.complete(new.job_id, new.lease_token, {"ok": True}).status is JobStatus.SUCCEEDED


def test_cancel_only_queued_job_owned_by_user(tmp_path):
    queue = SQLiteTaskQueue(tmp_path / "queue.sqlite3")
    job = queue.enqueue("owner", "work", {})
    assert queue.cancel(job.job_id, "other") is False
    assert queue.cancel(job.job_id, "owner") is True
    assert queue.get(job.job_id).status is JobStatus.CANCELLED


def test_delayed_job_is_not_claimed_early(tmp_path):
    queue = SQLiteTaskQueue(tmp_path / "queue.sqlite3")
    queue.enqueue("owner", "work", {}, delay=timedelta(seconds=30))
    assert queue.claim_next() is None


def test_invalid_queue_arguments(tmp_path):
    queue = SQLiteTaskQueue(tmp_path / "queue.sqlite3")
    with pytest.raises(ValueError):
        queue.enqueue("owner", "work", {}, max_attempts=0)
    with pytest.raises(ValueError):
        queue.claim_next(lease=timedelta(0))
