from datetime import timedelta
from types import SimpleNamespace

import pytest

from app.queue.store import JobStatus
from app.worker.process import build_handlers, create_worker, prepare_research
from app.worker.runtime import HandlerRegistry, TaskHandler, Worker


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


def make_job(task_type="research.prepare", payload=None, lease_token="lease-1"):
    return SimpleNamespace(
        job_id="job-1",
        user_id="owner-1",
        task_type=task_type,
        payload=payload if payload is not None else {"query": "market"},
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
    with pytest.raises(PermissionError, match="Side-effecting handlers require"):
        registry.register(TaskHandler("publish.listing", lambda job: {}, side_effecting=True))


def test_worker_does_not_claim_when_queue_is_empty():
    queue = FakeQueue()
    assert Worker(queue, HandlerRegistry()).run_once() is False
    assert queue.completed == []


def test_worker_rejects_short_lease():
    with pytest.raises(ValueError, match="at least three seconds"):
        Worker(FakeQueue(), HandlerRegistry(), lease=timedelta(seconds=2))


def test_research_handler_only_prepares_and_does_not_claim_external_research():
    result = prepare_research(make_job(payload={"query": "market research"}))
    assert result["status"] == "prepared"
    assert "no external research" in result["note"]


def test_research_handler_rejects_missing_query():
    with pytest.raises(ValueError, match="research query is required"):
        prepare_research(make_job(payload={}))


def test_build_handlers_registers_only_safe_research_handler():
    assert build_handlers().get("research.prepare").side_effecting is False


def test_create_worker_requires_database_url(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL is required"):
        create_worker()


def test_create_worker_rejects_invalid_lease_before_pool_creation():
    with pytest.raises(ValueError, match="at least 3"):
        create_worker("postgresql://unused", lease_seconds=2)


class FakeApprovalRepository:
    def __init__(self, allowed=True):
        self.allowed = allowed
        self.calls = []

    def consume(self, owner_id, action_id, action_type, payload):
        self.calls.append((owner_id, action_id, action_type, payload))
        if not self.allowed:
            return None
        return {"status": "consumed", "owner_id": owner_id}


def test_approved_handler_consumes_exact_owner_action_before_side_effect():
    approvals = FakeApprovalRepository()
    registry = HandlerRegistry(approvals)
    effects = []
    registry.register_approved(
        TaskHandler("store.publish", lambda job: effects.append(job.job_id) or {"ok": True},
                    side_effecting=True)
    )
    job = make_job(
        task_type="store.publish",
        payload={
            "approval_id": "approval-123",
            "action_type": "store.publish",
            "action_payload": {"listing_id": "listing-1"},
        },
    )
    queue = FakeQueue(job)

    assert Worker(queue, registry).run_once() is True
    assert approvals.calls == [
        ("owner-1", "approval-123", "store.publish", {"listing_id": "listing-1"})
    ]
    assert effects == ["job-1"]
    assert queue.completed[0][2] == {"ok": True}


def test_approved_handler_never_runs_effect_without_matching_approval():
    approvals = FakeApprovalRepository(allowed=False)
    registry = HandlerRegistry(approvals)
    effects = []
    registry.register_approved(
        TaskHandler("store.publish", lambda job: effects.append("ran") or {}, side_effecting=True)
    )
    job = make_job(
        task_type="store.publish",
        payload={
            "approval_id": "approval-123",
            "action_type": "store.publish",
            "action_payload": {"listing_id": "listing-1"},
        },
    )
    queue = FakeQueue(job)

    Worker(queue, registry).run_once()
    assert effects == []
    assert queue.completed == []
    assert queue.failed == [("job-1", "lease-1", "PermissionError")]


def test_approved_handler_requires_repository_and_complete_payload():
    registry = HandlerRegistry()
    with pytest.raises(PermissionError, match="repository is required"):
        registry.register_approved(
            TaskHandler("store.publish", lambda job: {}, side_effecting=True)
        )

    approvals = FakeApprovalRepository()
    registry = HandlerRegistry(approvals)
    registry.register_approved(
        TaskHandler("store.publish", lambda job: {}, side_effecting=True)
    )
    queue = FakeQueue(make_job(task_type="store.publish", payload={}))
    Worker(queue, registry).run_once()
    assert approvals.calls == []
    assert queue.failed == [("job-1", "lease-1", "PermissionError")]


def test_approved_handler_rejects_action_type_not_matching_registered_handler():
    approvals = FakeApprovalRepository()
    registry = HandlerRegistry(approvals)
    effects = []
    registry.register_approved(
        TaskHandler("store.publish", lambda job: effects.append("ran") or {}, side_effecting=True)
    )
    queue = FakeQueue(make_job(
        task_type="store.publish",
        payload={
            "approval_id": "approval-123",
            "action_type": "store.delete",
            "action_payload": {"listing_id": "listing-1"},
        },
    ))

    Worker(queue, registry).run_once()
    assert approvals.calls == []
    assert effects == []
    assert queue.failed == [("job-1", "lease-1", "PermissionError")]
