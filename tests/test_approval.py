import pytest

from app.core.approval import ActionRequest, ActionStatus, require_approval


def test_sensitive_action_starts_unapproved():
    request = ActionRequest.propose("purchase_inventory", {"sku": "SKU-1", "quantity": 2})
    assert request.status is ActionStatus.PROPOSED
    with pytest.raises(PermissionError):
        require_approval(request)


def test_explicit_approval_unlocks_action():
    request = ActionRequest.propose("publish_listing", {"sku": "SKU-2"})
    approved = request.approve("account_owner")
    assert approved.status is ActionStatus.APPROVED
    assert approved.approved_by == "account_owner"
    require_approval(approved)


def test_rejected_action_cannot_be_executed():
    request = ActionRequest.propose("issue_refund", {"order_id": "ORDER-1"}).reject()
    with pytest.raises(PermissionError):
        require_approval(request)


def test_only_proposed_actions_can_be_approved_once():
    approved = ActionRequest.propose("purchase_inventory", {}).approve("owner")
    with pytest.raises(ValueError):
        approved.approve("owner")
