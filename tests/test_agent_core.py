import pytest

from app.agent.models import AgentTask, TaskStatus
from app.agent.planner import plan_task
from app.agent.tools import ToolRegistry, ToolSpec


def test_planner_creates_read_only_research_plan():
    task = plan_task(AgentTask.create("owner", "research best-selling planners"))
    assert task.status is TaskStatus.PLANNED
    assert task.steps[0].tool_name == "research.prepare"
    assert task.steps[0].requires_approval is False


def test_planner_stops_sensitive_action_for_approval():
    task = plan_task(AgentTask.create("owner", "buy 10 units of SKU-1"))
    assert task.status is TaskStatus.WAITING_APPROVAL
    assert task.steps[0].requires_approval is True


def test_unknown_request_is_not_guessed_into_execution():
    task = plan_task(AgentTask.create("owner", "do the thing we discussed"))
    assert task.status is TaskStatus.PLANNED
    assert task.steps[0].tool_name == "task.clarify"


def test_registry_blocks_unapproved_side_effects():
    registry = ToolRegistry()
    registry.register(ToolSpec("orders.refund", lambda args: {"ok": True}, side_effecting=True))
    with pytest.raises(PermissionError):
        registry.invoke("orders.refund", {"order_id": "123"})
    assert registry.invoke("orders.refund", {"order_id": "123"}, approved=True) == {"ok": True}


def test_registry_rejects_unknown_tools():
    with pytest.raises(LookupError):
        ToolRegistry().invoke("shell.exec", {})
