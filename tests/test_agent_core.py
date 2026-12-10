import pytest

from app.agent.models import AgentTask, StepStatus, TaskStatus, TaskStep
from app.agent.planner import plan_task
from app.agent.runtime import AgentRuntime
from app.agent.tools import ToolRegistry, ToolSpec
from app.core.approval import ActionRequest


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
    registry.register(ToolSpec("orders.refund", lambda args: {"ok": True}, side_effecting=True, approval_action="refund"))
    with pytest.raises(PermissionError):
        registry.invoke("orders.refund", {"order_id": "123"})
    approval = ActionRequest.propose("refund", {"order_id": "123"}).approve("owner")
    assert registry.invoke("orders.refund", {"order_id": "123"}, approval=approval) == {"ok": True}


def test_registry_rejects_unknown_tools():
    with pytest.raises(LookupError):
        ToolRegistry().invoke("shell.exec", {})


def test_runtime_executes_allow_listed_read_only_step():
    registry = ToolRegistry()
    registry.register(ToolSpec("research.prepare", lambda args: {"query": args["query"]}))
    task = plan_task(AgentTask.create("owner", "research market demand"))
    result = AgentRuntime(registry).run(task)
    assert result.status is TaskStatus.SUCCEEDED
    assert result.steps[0].status is StepStatus.SUCCEEDED
    assert result.steps[0].result == {"query": "research market demand"}


def test_runtime_requires_approved_action_record_for_side_effect():
    registry = ToolRegistry()
    registry.register(ToolSpec("orders.refund", lambda args: {"ok": True}, side_effecting=True, approval_action="refund"))
    task = AgentTask.create("owner", "refund order")
    task = AgentTask(task.task_id, task.user_id, task.request, TaskStatus.PLANNED,
                     (TaskStep("Refund", "orders.refund", {"order_id": "123"}),), task.created_at)
    runtime = AgentRuntime(registry)
    blocked = runtime.run(task)
    assert blocked.status is TaskStatus.FAILED
    assert blocked.steps[0].status is StepStatus.FAILED

    approval = ActionRequest.propose("refund", {"order_id": "123"}).approve("owner")
    mismatched = ActionRequest.propose("purchase_inventory", {"order_id": "123"}).approve("owner")
    rejected = runtime.run(task, approvals={"orders.refund": mismatched})
    assert rejected.status is TaskStatus.FAILED

    allowed = runtime.run(task, approvals={"orders.refund": approval})
    assert allowed.status is TaskStatus.SUCCEEDED
    assert allowed.steps[0].result == {"ok": True}


def test_runtime_does_not_execute_tasks_waiting_for_approval():
    registry = ToolRegistry()
    called = []
    registry.register(ToolSpec("approval.request", lambda args: called.append(args) or {"ok": True}))
    task = plan_task(AgentTask.create("owner", "buy item"))
    result = AgentRuntime(registry).run(task)
    assert result.status is TaskStatus.WAITING_APPROVAL
    assert called == []
