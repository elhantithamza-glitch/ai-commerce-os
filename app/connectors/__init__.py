"""Read-only commerce connector contracts."""
from app.connectors.registry import ConnectorRegistry
from app.connectors.types import ConnectorStatus, ReadScope, StoreConnector

__all__ = ["ConnectorRegistry", "ConnectorStatus", "ReadScope", "StoreConnector"]
