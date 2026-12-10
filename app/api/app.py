"""FastAPI application factory; dependencies are injected by the deployment."""
from __future__ import annotations

from fastapi import Depends, FastAPI

from app.api.auth import require_api_token
from app.connectors.registry import ConnectorRegistry


def create_app(registry: ConnectorRegistry) -> FastAPI:
    """Create an API around an explicitly configured connector registry."""
    api = FastAPI(
        title="AI Commerce OS API",
        version="0.1.0",
        description="Read-only commerce operations API.",
        docs_url=None,
        redoc_url=None,
    )

    @api.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @api.get("/v1/connectors", dependencies=[Depends(require_api_token)], tags=["connectors"])
    def connector_statuses() -> dict[str, dict[str, dict[str, str]]]:
        return {
            "connectors": {
                platform: {"status": status.value}
                for platform, status in registry.statuses().items()
            }
        }

    return api
