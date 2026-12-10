"""Explicit approval primitives for sensitive commerce operations."""
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from uuid import uuid4


class ActionStatus(StrEnum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXECUTED = "executed"
    FAILED = "failed"


SENSITIVE_ACTIONS = frozenset({
    "purchase_inventory",
    "publish_listing",
    "change_listing_price",
    "issue_refund",
    "create_shipping_label",
    "withdraw_funds",
    "delete_account",
})


@dataclass(frozen=True, slots=True)
class ActionRequest:
    action_id: str
    action_type: str
    payload: dict
    status: ActionStatus
    created_at: datetime
    approved_by: str | None = None
    approved_at: datetime | None = None

    @classmethod
    def propose(cls, action_type: str, payload: dict) -> "ActionRequest":
        if not action_type.strip():
            raise ValueError("action_type is required")
        return cls(
            action_id=str(uuid4()),
            action_type=action_type,
            payload=payload,
            status=ActionStatus.PROPOSED,
            created_at=datetime.now(timezone.utc),
        )

    def approve(self, approver: str) -> "ActionRequest":
        if self.status is not ActionStatus.PROPOSED:
            raise ValueError("Only proposed actions can be approved")
        if not approver.strip():
            raise ValueError("An approver identity is required")
        return ActionRequest(
            action_id=self.action_id,
            action_type=self.action_type,
            payload=self.payload,
            status=ActionStatus.APPROVED,
            created_at=self.created_at,
            approved_by=approver,
            approved_at=datetime.now(timezone.utc),
        )

    def reject(self) -> "ActionRequest":
        if self.status is not ActionStatus.PROPOSED:
            raise ValueError("Only proposed actions can be rejected")
        return ActionRequest(
            action_id=self.action_id,
            action_type=self.action_type,
            payload=self.payload,
            status=ActionStatus.REJECTED,
            created_at=self.created_at,
        )


def require_approval(request: ActionRequest) -> None:
    """Raise unless an action has an explicit approval record."""
    if request.status is not ActionStatus.APPROVED or not request.approved_by:
        raise PermissionError("Explicit approval is required before execution")
