"""Minimal deterministic runtime for executing planned, allow-listed steps."""
from dataclasses import replace

from app.agent.models import AgentTask, StepStatus, TaskStatus
from app.agent.tools import ToolRegistry
from app.core.approval import ActionRequest, require_approval


class AgentRuntime:
    """Execute planned steps in order; sensitive tools require an approval record."""

    def __init__(self, registry: ToolRegistry) -> None:
        self.registry = registry

    def run(
        self,
        task: AgentTask,
        *,
        approvals: dict[str, ActionRequest] | None = None,
    ) -> AgentTask:
        if task.status is TaskStatus.WAITING_APPROVAL:
            return task
        if task.status is not TaskStatus.PLANNED:
            raise ValueError("Only planned tasks can be run")

        approvals = approvals or {}
        completed = []
        failed = False

        for step in task.steps:
            try:
                tool = self.registry.get(step.tool_name)
                if tool.side_effecting:
                    approval = approvals.get(step.tool_name)
                    if approval is None:
                        raise PermissionError("Explicit approval is required for this tool")
                    expected_action = tool.approval_action
                    if not expected_action or approval.action_type != expected_action:
                        raise PermissionError("Approval does not match the requested action")
                    require_approval(approval)
                result = self.registry.invoke(
                    step.tool_name,
                    step.arguments,
                    approved=tool.side_effecting,
                )
                completed.append(replace(step, status=StepStatus.SUCCEEDED, result=result))
            except Exception as exc:  # noqa: BLE001 - tool failures become durable task failures
                failed = True
                completed.append(replace(step, status=StepStatus.FAILED, error=str(exc)))
                break

        completed.extend(
            replace(step, status=StepStatus.SKIPPED)
            for step in task.steps[len(completed):]
        )
        return replace(
            task,
            steps=tuple(completed),
            status=TaskStatus.FAILED if failed else TaskStatus.SUCCEEDED,
        )
