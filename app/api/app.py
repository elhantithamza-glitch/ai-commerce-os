"""FastAPI application factory; persistence and identity are injected by deployment."""

from typing import Annotated, Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.api.auth import get_current_owner, get_service_owner, require_api_token
from app.approvals.postgres import PostgresApprovalRepository
from app.connectors.registry import ConnectorRegistry
from app.integrations.shopify.oauth import ShopifyOAuthError
from app.queue.postgres import PostgresTaskQueue
from app.services.accounts import StoreAccountService
from app.services.shopify_oauth_callback import (
    ShopifyOAuthCallbackService,
    complete_shopify_callback_from_state,
)


class CreateAccountRequest(BaseModel):
    platform: str = Field(min_length=1, max_length=32)
    external_account_id: str = Field(min_length=1, max_length=256)
    display_name: str | None = Field(default=None, max_length=200)


class AccountStatusRequest(BaseModel):
    status: str = Field(min_length=1, max_length=32)


class ProposeApprovalRequest(BaseModel):
    action_type: str = Field(min_length=1, max_length=128)
    payload: dict = Field(default_factory=dict)


class ApprovalDecisionRequest(BaseModel):
    approve: bool


class CreateJobRequest(BaseModel):
    task_type: Literal["research.prepare"]
    payload: dict = Field(default_factory=dict)


def create_app(
    registry: ConnectorRegistry,
    account_service: StoreAccountService | None = None,
    approval_repository: PostgresApprovalRepository | None = None,
    task_queue: PostgresTaskQueue | None = None,
    shopify_oauth_callback: ShopifyOAuthCallbackService | None = None,
    shopify_oauth_state_resolver=None,
) -> FastAPI:
    api = FastAPI(
        title="AI Commerce OS API",
        version="0.3.0",
        description="Approval-first commerce operations API with a read-only service bridge.",
        docs_url=None,
        redoc_url=None,
    )

    @api.get("/v1/oauth/shopify/callback", tags=["shopify-oauth"])
    def shopify_oauth_callback_endpoint(request: Request):
        """Complete Shopify OAuth using signed query data and server-side state."""
        if shopify_oauth_callback is None or shopify_oauth_state_resolver is None:
            raise HTTPException(status_code=503, detail="Shopify OAuth is not configured")
        query = dict(request.query_params)
        try:
            result = complete_shopify_callback_from_state(
                shopify_oauth_callback, shopify_oauth_state_resolver, query=query
            )
            if account_service is not None:
                updated = account_service.set_status(
                    owner_id=result.owner_id,
                    account_id=result.account_id,
                    status="connected",
                )
                if not updated:
                    raise LookupError("Connected Shopify account record was not found")
        except ShopifyOAuthError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except (ValueError, LookupError):
            raise HTTPException(status_code=400, detail="Shopify OAuth callback could not be completed") from None
        return {
            "status": "connected",
            "account_id": result.account_id,
            "shop_domain": result.shop_domain,
            "granted_scopes": sorted(result.granted_scopes),
            "verification_status": result.verification_status,
        }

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

    @api.get("/v1/integration/accounts", tags=["integration"])
    def integration_list_accounts(
        owner_id: Annotated[str, Depends(get_service_owner)],
        service: Annotated[StoreAccountService, Depends(accounts)],
    ) -> dict[str, list[dict[str, str | None]]]:
        """Read-only account inventory for the authenticated control-plane tenant."""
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

    @api.get("/v1/integration/connectors", tags=["integration"])
    def integration_connector_statuses(
        _: Annotated[str, Depends(get_service_owner)],
    ) -> dict[str, dict[str, dict[str, str]]]:
        """Read-only connector capability/status inventory for the control plane."""
        return {
            "connectors": {
                platform: {"status": connector_status.value}
                for platform, connector_status in registry.statuses().items()
            }
        }

    @api.post("/v1/accounts", status_code=201, tags=["accounts"])
    def create_account(
        payload: CreateAccountRequest,
        owner_id: Annotated[str, Depends(get_current_owner)],
        service: Annotated[StoreAccountService, Depends(accounts)],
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
        owner_id: Annotated[str, Depends(get_current_owner)],
        service: Annotated[StoreAccountService, Depends(accounts)],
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

    def jobs() -> PostgresTaskQueue:
        if task_queue is None:
            raise HTTPException(status_code=503, detail="Task queue is not configured")
        return task_queue

    def job_view(item) -> dict:
        return {
            "job_id": item.job_id,
            "task_type": item.task_type,
            "status": item.status.value,
            "attempts": item.attempts,
            "max_attempts": item.max_attempts,
            "created_at": item.created_at,
            "updated_at": item.updated_at,
            "result": item.result,
            "last_error": item.last_error,
        }

    @api.post("/v1/jobs", status_code=202, tags=["jobs"])
    def enqueue_job(
        payload: CreateJobRequest,
        owner_id: Annotated[str, Depends(get_current_owner)],
        queue: Annotated[PostgresTaskQueue, Depends(jobs)],
    ) -> dict:
        try:
            item = queue.enqueue(owner_id, payload.task_type, payload.payload)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        return job_view(item)

    @api.get("/v1/jobs/failed", tags=["jobs"])
    def list_failed_jobs(
        owner_id: Annotated[str, Depends(get_current_owner)],
        queue: Annotated[PostgresTaskQueue, Depends(jobs)],
        limit: int = Query(default=100, ge=1, le=200),
    ) -> dict[str, list[dict]]:
        return {"jobs": [
            job_view(item) for item in queue.list_failed_for_owner(owner_id, limit=limit)
        ]}

    @api.post("/v1/jobs/{job_id}/retry", status_code=202, tags=["jobs"])
    def retry_failed_job(
        job_id: str,
        owner_id: Annotated[str, Depends(get_current_owner)],
        queue: Annotated[PostgresTaskQueue, Depends(jobs)],
    ) -> dict:
        item = queue.retry_failed(job_id, owner_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Retryable failed job not found")
        return job_view(item)

    @api.get("/v1/jobs/{job_id}", tags=["jobs"])
    def get_job(
        job_id: str,
        owner_id: Annotated[str, Depends(get_current_owner)],
        queue: Annotated[PostgresTaskQueue, Depends(jobs)],
    ) -> dict:
        item = queue.get(job_id)
        if item is None or item.user_id != owner_id:
            raise HTTPException(status_code=404, detail="Job not found")
        return job_view(item)

    @api.post("/v1/jobs/{job_id}/cancel", tags=["jobs"])
    def cancel_job(
        job_id: str,
        owner_id: Annotated[str, Depends(get_current_owner)],
        queue: Annotated[PostgresTaskQueue, Depends(jobs)],
    ) -> dict[str, str]:
        if not queue.cancel(job_id, owner_id):
            raise HTTPException(status_code=404, detail="Queued job not found")
        return {"status": "cancelled"}

    def approvals() -> PostgresApprovalRepository:
        if approval_repository is None:
            raise HTTPException(status_code=503, detail="Approval storage is not configured")
        return approval_repository

    @api.get("/v1/approvals", tags=["approvals"])
    def list_approvals(
        owner_id: Annotated[str, Depends(get_current_owner)],
        repository: Annotated[PostgresApprovalRepository, Depends(approvals)],
    ) -> dict[str, list[dict]]:
        return {"approvals": repository.list_for_owner(owner_id)}

    @api.get("/v1/approval-events", tags=["approvals"])
    def list_approval_events(
        owner_id: Annotated[str, Depends(get_current_owner)],
        repository: Annotated[PostgresApprovalRepository, Depends(approvals)],
        limit: int = Query(default=100, ge=1, le=200),
    ) -> dict[str, list[dict]]:
        try:
            return {"events": repository.events_for_owner(owner_id, limit=limit)}
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None

    @api.post("/v1/approvals", status_code=201, tags=["approvals"])
    def propose_approval(
        payload: ProposeApprovalRequest,
        owner_id: Annotated[str, Depends(get_current_owner)],
        repository: Annotated[PostgresApprovalRepository, Depends(approvals)],
    ) -> dict:
        try:
            return repository.propose(owner_id, payload.action_type, payload.payload)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None

    @api.post("/v1/approvals/{action_id}/decision", tags=["approvals"])
    def decide_approval(
        action_id: str,
        payload: ApprovalDecisionRequest,
        owner_id: Annotated[str, Depends(get_current_owner)],
        repository: Annotated[PostgresApprovalRepository, Depends(approvals)],
    ) -> dict[str, str]:
        changed = repository.decide(owner_id, action_id, approve=payload.approve)
        if not changed:
            raise HTTPException(status_code=404, detail="Pending approval not found")
        return {"status": "approved" if payload.approve else "rejected"}

    @api.get("/v1/approvals/{action_id}", tags=["approvals"])
    def get_approval(
        action_id: str,
        owner_id: Annotated[str, Depends(get_current_owner)],
        repository: Annotated[PostgresApprovalRepository, Depends(approvals)],
    ) -> dict:
        record = repository.get(owner_id, action_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Approval not found")
        return record

    return api
