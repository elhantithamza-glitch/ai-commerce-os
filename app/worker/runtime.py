"""Lease-aware worker for explicitly registered, read-only task handlers."""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Protocol

from app.queue.store import JobRecord

logger = logging.getLogger(__name__)


class QueueProtocol(Protocol):
    def claim_next(self, *, lease: timedelta = ...) -> JobRecord | None: ...
    def extend_lease(
        self, job_id: str, lease_token: str, *, lease: timedelta = ...
    ) -> JobRecord: ...
    def complete(self, job_id: str, lease_token: str, result: dict[str, Any]) -> JobRecord: ...
    def fail(
        self, job_id: str, lease_token: str, error: str, *, retry_delay: timedelta = ...
    ) -> JobRecord: ...


@dataclass(frozen=True, slots=True)
class TaskHandler:
    name: str
    callback: Callable[[JobRecord], dict[str, Any]]
    side_effecting: bool = False


class ApprovalProtocol(Protocol):
    def consume(
        self, owner_id: str, action_id: str, action_type: str, payload: dict[str, Any]
    ) -> dict[str, Any] | None: ...


class HandlerRegistry:
    """Explicit allow-list with a separate approval-gated registration path."""

    def __init__(self, approvals: ApprovalProtocol | None = None) -> None:
        self._handlers: dict[str, TaskHandler] = {}
        self._approvals = approvals

    def register(self, handler: TaskHandler) -> None:
        if not handler.name.strip() or handler.name in self._handlers:
            raise ValueError("Handler name must be non-empty and unique")
        if handler.side_effecting:
            raise PermissionError(
                "Side-effecting handlers require register_approved and durable approvals"
            )
        self._handlers[handler.name] = handler

    def register_approved(self, handler: TaskHandler) -> None:
        """Consume a matching owner approval immediately before invoking an effect.

        This is at-most-once authorization, not a distributed transaction with the
        external platform. A crash after consumption requires a fresh approval.
        """
        if not handler.name.strip() or handler.name in self._handlers:
            raise ValueError("Handler name must be non-empty and unique")
        if not handler.side_effecting:
            raise ValueError("register_approved is only for side-effecting handlers")
        if self._approvals is None:
            raise PermissionError("Durable approval repository is required")

        def approved_callback(job: JobRecord) -> dict[str, Any]:
            approval_id = job.payload.get("approval_id")
            action_type = job.payload.get("action_type")
            action_payload = job.payload.get("action_payload")
            if (
                not isinstance(approval_id, str) or not approval_id
                or not isinstance(action_type, str) or not action_type
                or not isinstance(action_payload, dict)
                or action_type != handler.name
            ):
                raise PermissionError(
                    "A valid approval reference, matching handler action type, and payload are required"
                )
            approval = self._approvals.consume(
                job.user_id, approval_id, action_type, action_payload
            )
            if approval is None:
                raise PermissionError("No matching, approved, unexpired approval is available")
            return handler.callback(job)

        self._handlers[handler.name] = TaskHandler(
            handler.name, approved_callback, side_effecting=True
        )

    def get(self, name: str) -> TaskHandler:
        try:
            return self._handlers[name]
        except KeyError:
            raise LookupError(f"Task type is not allow-listed: {name}") from None


class Worker:
    """Process one queue job at a time and renew its lease while the handler runs."""

    def __init__(
        self,
        queue: QueueProtocol,
        handlers: HandlerRegistry,
        *,
        lease: timedelta = timedelta(minutes=2),
        poll_interval: float = 1.0,
        retry_delay: timedelta = timedelta(seconds=5),
    ) -> None:
        if lease.total_seconds() < 3:
            raise ValueError("lease must be at least three seconds")
        if poll_interval <= 0:
            raise ValueError("poll_interval must be positive")
        if retry_delay.total_seconds() < 0:
            raise ValueError("retry_delay cannot be negative")
        self.queue = queue
        self.handlers = handlers
        self.lease = lease
        self.poll_interval = poll_interval
        self.retry_delay = retry_delay
        self._stop = threading.Event()

    def stop(self) -> None:
        """Request graceful shutdown after the current job."""
        self._stop.set()

    def run_once(self) -> bool:
        job = self.queue.claim_next(lease=self.lease)
        if job is None:
            return False
        if not job.lease_token:
            logger.error("Claimed job %s has no lease token", job.job_id)
            return True

        lease_lost = threading.Event()
        heartbeat_stop = threading.Event()
        heartbeat = threading.Thread(
            target=self._heartbeat,
            args=(job, lease_lost, heartbeat_stop),
            name=f"lease-{job.job_id}",
            daemon=True,
        )
        heartbeat.start()
        try:
            handler = self.handlers.get(job.task_type)
            result = handler.callback(job)
            if not isinstance(result, dict):
                raise TypeError("Task handlers must return a dictionary")
            if lease_lost.is_set():
                logger.warning("Lease lost for job %s; refusing stale completion", job.job_id)
                return True
            self.queue.complete(job.job_id, job.lease_token, result)
        except PermissionError:
            if not lease_lost.is_set():
                self._fail(job, "PermissionError")
        except Exception as exc:
            if not lease_lost.is_set():
                logger.exception("Task %s failed", job.job_id)
                self._fail(job, type(exc).__name__)
        finally:
            heartbeat_stop.set()
            heartbeat.join(timeout=max(1.0, self.lease.total_seconds() / 2))
        return True

    def run_forever(self) -> None:
        """Poll until stop() is called; finish the current job before exiting."""
        while not self._stop.is_set():
            if not self.run_once():
                self._stop.wait(self.poll_interval)

    def _fail(self, job: JobRecord, error: str) -> None:
        try:
            self.queue.fail(
                job.job_id, job.lease_token or "", error, retry_delay=self.retry_delay
            )
        except PermissionError:
            logger.warning("Lease expired before failure could be recorded for %s", job.job_id)

    def _heartbeat(
        self, job: JobRecord, lease_lost: threading.Event, stop: threading.Event
    ) -> None:
        interval = max(1.0, self.lease.total_seconds() / 3)
        while not stop.wait(interval):
            try:
                self.queue.extend_lease(
                    job.job_id, job.lease_token or "", lease=self.lease
                )
            except Exception:
                logger.exception("Could not renew lease for job %s", job.job_id)
                lease_lost.set()
                return
