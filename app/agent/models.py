"""Typed domain models for resumable agent tasks."""
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from uuid import uuid4


class TaskStatus(StrEnum):
    CREATED = "created"
    PLANNED = "planned"
    WAITING_APPROVAL = "waiting_approval"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class StepStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass(frozen=True, slots=True)
class TaskStep:
    name: str
    tool_name: str
    arguments: dict = field(default_factory=dict)
    requires_approval: bool = False
    status: StepStatus = StepStatus.PENDING
    result: dict | None = None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class AgentTask:
    task_id: str
    user_id: str
    request: str
    status: TaskStatus
    steps: tuple[TaskStep, ...] = ()
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    @classmethod
    def create(cls, user_id: str, request: str) -> "AgentTask":
        if not user_id.strip():
            raise ValueError("user_id is required")
        if not request.strip():
            raise ValueError("request is required")
        return cls(str(uuid4()), user_id, request.strip(), TaskStatus.CREATED)
