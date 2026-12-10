"""FastAPI application factory; persistence and identity are injected by deployment."""
from __future__ import annotations

from typing import Annotated

from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.api.auth import get_current_owner, require_api_token
from app.connectors.registry import ConnectorRegistry
from app.services.accounts import StoreAccountService


class CreateAccountRequest(BaseModel):
    platform: str = Field(min_length=1, max_length=32)
    external_account_id: str = Field(min_length=1, max_length=256)
    display_name: str | None = Field(default=None, max_length=200)


class AccountStatusRequest(BaseModel):
    status: str = Field(min_length=1, max_length=32)


def create_app(
    registry: ConnectorRegistry,
    account_service: StoreAccountService | None = None,
) -> FastAPI:
    api = FastAPI(
        title="AI Commerce OS API",
        version="0.2.0",
        description="Read-only commerce operations API.",
        docs_url=None,
        redoc_url=None,
    )

    @api.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @api.get(
        "/v1/connectors",
        dependencies=[Depends(require_api_token)],
        tags=["connectors"],
    )
    def connector_statuses() -> dict[str, dict[str, dict[str, str]]]:
        return {
            "connectors": {
                platform: {"status": connector_status.value}
                for platform, connector_status in registry.statuses().items()
            }
        }

    def accounts() -> StoreAccountService:
        if account_service is None:
            raise HTTPException(status_code=503, detail="Account storage is not configured")
        return account_service

    @api.get("/v1/accounts", tags=["accounts"])
    def list_accounts(
        owner_id: Annotated[str, Depends(get_current_owner)],
        service: Annotated[StoreAccountService, Depends(accounts)],
    ) -> dict[str, list[dict[str, str | None]]]:
        return {"accounts": [
            {
                "id": item.id,
                "platform": item.platform,
                "external_account_id": item.external_account_id,
                "display_name": item.display_name,
                "connection_status": item.connection_status,
            }
            for item in service.list_for_owner(owner_id)
        ]}

    @api.post("/v1/accounts", status_code=201, tags=["accounts"])
    def create_account(
        payload: CreateAccountRequest,
        owner_id: Annotated[str, Depends(get_current_owner)],
        service: StoreAccountService = Depends(accounts),
    ) -> dict[str, str | None]:
        try:
            item = service.create(
                account_id=str(uuid4()),
                owner_id=owner_id,
                platform=payload.platform,
                external_account_id=payload.external_account_id,
                display_name=payload.display_name,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        return {
            "id": item.id,
            "platform": item.platform,
            "external_account_id": item.external_account_id,
            "display_name": item.display_name,
            "connection_status": item.connection_status,
        }

    @api.patch("/v1/accounts/{account_id}/status", tags=["accounts"])
    def update_account_status(
        account_id: str,
        payload: AccountStatusRequest,
        owner_id: str = Depends(get_current_owner),
        service: StoreAccountService = Depends(accounts),
    ) -> dict[str, str]:
        try:
            updated = service.set_status(
                owner_id=owner_id, account_id=account_id, status=payload.status
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        if not updated:
            raise HTTPException(status_code=404, detail="Account not found")
        return {"status": "updated"}

    return api
