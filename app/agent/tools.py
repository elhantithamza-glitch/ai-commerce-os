"""Allow-listed tool registry with explicit side-effect metadata."""
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    handler: Callable[[dict], dict]
    side_effecting: bool = False
    description: str = ""
    approval_action: str | None = None


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, tool: ToolSpec) -> None:
        if not tool.name.strip() or tool.name in self._tools:
            raise ValueError("Tool name must be non-empty and unique")
        self._tools[tool.name] = tool

    def get(self, name: str) -> ToolSpec:
        try:
            return self._tools[name]
        except KeyError:
            raise LookupError(f"Tool is not allow-listed: {name}") from None

    def invoke(self, name: str, arguments: dict, *, approved: bool = False) -> dict:
        tool = self.get(name)
        if tool.side_effecting and not approved:
            raise PermissionError("Explicit approval is required for this tool")
        result = tool.handler(arguments)
        if not isinstance(result, dict):
            raise TypeError("Tool handlers must return a dictionary")
        return result
