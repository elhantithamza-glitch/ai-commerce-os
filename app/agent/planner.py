"""Conservative starter planner; it proposes work but never executes it."""
from app.agent.models import AgentTask, TaskStatus, TaskStep

from app.core.approval import SENSITIVE_ACTIONS


READ_ONLY_PREFIXES = ("research ", "search ", "analyze ", "summarize ", "find ")


def plan_task(task: AgentTask) -> AgentTask:
    """Create a safe initial plan from explicit intent categories.

    Unknown requests are deliberately not guessed into executable actions.
    """
    request = task.request.strip()
    lowered = request.lower()
    if any(lowered.startswith(prefix) for prefix in READ_ONLY_PREFIXES):
        step = TaskStep(
            name="Prepare research request",
            tool_name="research.prepare",
            arguments={"query": request},
            requires_approval=False,
        )
    elif any(word in lowered for word in ("buy ", "purchase ", "pay ", "refund ", "publish ", "delete ")):
        action = next((name for name in SENSITIVE_ACTIONS if name.split("_")[0] in lowered), "sensitive_action")
        step = TaskStep(
            name="Request explicit user approval",
            tool_name="approval.request",
            arguments={"action_type": action, "request": request},
            requires_approval=True,
        )
        return AgentTask(task.task_id, task.user_id, task.request, TaskStatus.WAITING_APPROVAL, (step,), task.created_at)
    else:
        step = TaskStep(
            name="Clarify task before execution",
            tool_name="task.clarify",
            arguments={"request": request},
            requires_approval=False,
        )
    return AgentTask(task.task_id, task.user_id, task.request, TaskStatus.PLANNED, (step,), task.created_at)
