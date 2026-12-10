from datetime import timedelta
from types import SimpleNamespace

import pytest

from app.queue.store import JobStatus
from app.worker import HandlerRegistry, TaskHandler, Worker


class FakeQueue:
    def __init__(self, job=None):
        self.job = job
        self.completed = []
        self.failed = []
        self.extended = []

    def claim_next(self, *, lease):
        return self.job

    def extend_lease(self, job_id, lease_token, *, lease):
        self.extended.append((job_id, lease_token))
        return self.job

    def complete(self, job_id, lease_token, result):
        self.completed.append((job_id, lease_token, result))
        return SimpleNamespace(status=JobStatus.SUCCEEDED)

    def fail(self, job_id, lease_token, error, *, retry_delay):
        self.failed.append((job_id, lease_token, error))
        return SimpleNamespace(status=JobStatus.FAILED)


def make_job(task_type="research.prepare", lease_token="lease-1"):
    return SimpleNamespace(
        job_id="job-1",
        user_id="owner-1",
        task_type=task_type,
        payload={"query": "market"},
        lease_token=lease_token,
    )


def test_worker_executes_only_registered_handler_and_completes():
    queue = FakeQueue(make_job())
    registry = HandlerRegistry()
    registry.register(TaskHandler("research.prepare", lambda job: {"prepared": True}))

    assert Worker(queue, registry).run_once() is True
    assert queue.completed == [("job-1", "lease-1", {"prepared": True})]
    assert queue.failed == []


def test_worker_fails_unknown_task_without_running_a_handler():
    queue = FakeQueue(make_job(task_type="untrusted.task"))
    worker = Worker(queue, HandlerRegistry())

    assert worker.run_once() is True
    assert queue.completed == []
    assert queue.failed == [("job-1", "lease-1", "LookupError")]


def test_side_effecting_handlers_are_rejected():
    registry = HandlerRegistry()
    with pytest.raises(PermissionError, match="Side-effecting handlers are disabled"):
        registry.register(TaskHandler("publish.listing", lambda job: {}, side_effecting=True))


def test_worker_does_not_claim_when_queue_is_empty():
    queue = FakeQueue()
    registry = HandlerRegistry()
    assert Worker(queue, registry).run_once() is False
    assert queue.completed == []


def test_worker_rejects_short_lease():
    with pytest.raises(ValueError, match="at least three seconds"):
        Worker(FakeQueue(), HandlerRegistry(), lease=timedelta(seconds=2))
