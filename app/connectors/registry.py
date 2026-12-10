"""Explicit registry for approved platform connector adapters."""
from __future__ import annotations

from app.connectors.types import ConnectorStatus, StoreConnector


class ConnectorRegistry:
    def __init__(self) -> None:
        self._connectors: dict[str, StoreConnector] = {}

    def register(self, connector: StoreConnector) -> None:
        platform = connector.platform.strip().lower()
        if not platform:
            raise ValueError("connector platform is required")
        if platform in self._connectors:
            raise ValueError(f"connector already registered: {platform}")
        self._connectors[platform] = connector

    def get(self, platform: str) -> StoreConnector:
        key = platform.strip().lower()
        try:
            connector = self._connectors[key]
        except KeyError as exc:
            raise LookupError(f"connector not registered: {key}") from exc
        if connector.status is not ConnectorStatus.READY:
            raise RuntimeError(f"connector is not ready: {key}")
        return connector

    def statuses(self) -> dict[str, ConnectorStatus]:
        return {name: connector.status for name, connector in sorted(self._connectors.items())}
