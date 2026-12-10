# Implementation status

## Initialized
- Python package and development configuration.
- Environment template with blank credentials and sandbox defaults.
- Approval request primitive with explicit approver identity.
- Sourcing-lane guardrails for wholesale, owned inventory, and gated digital products.
- eBay environment configuration validation.
- Unit tests for approval, sourcing, and configuration.

## Marketplace integrations (prototypes)
- **Shopify:** read-only Admin GraphQL products, orders, derived sales; OAuth authorization/callback validation, local encrypted SQLite token vault and token rotation. The production API runtime now registers the adapter automatically and exposes configuration readiness in the connector inventory without making a network request. HTTP callback routes, server-side one-time state/session storage, automatic refresh scheduler, production secret management, distributed token storage, webhooks and live-store verification remain outstanding. A `ready` status means configuration and read scopes are present, not that live credentials have been verified.
- **Etsy:** read-only Open API v3 listings, receipts/orders and derived sales; OAuth PKCE S256, read-only scopes, local encrypted SQLite token vault and refresh rotation. HTTP callback/session routes, server-side state/PKCE persistence, automatic refresh scheduler, production secret management, webhooks and live-account verification remain outstanding.
- **Gumroad:** read-only API v2 products and sales, cursor pagination, date/product filters, encrypted local SQLite token storage. OAuth consent/callback orchestration, production secret management and live-account verification remain outstanding.
- **eBay:** OAuth foundation with signed expiring state, read-only Inventory/Fulfillment scopes, encrypted local SQLite token vault, token refresh, read-only SKU/order reads and derived sales. Production callback/session routes, scheduled refresh, distributed secret management and live-account verification remain outstanding.
- No live marketplace account is connected.

## Unified read-only sync foundation (prototype)
- Platform-independent sync service calls registered Shopify, Etsy, Gumroad and eBay adapters for products, orders and sales.
- PostgreSQL schema for store accounts, normalized commerce records and sync runs is in `migrations/001_initial.sql`.
- PostgreSQL repository uses idempotent upserts keyed by account, record type and external ID.
- Sync failures are isolated per data type and raw exception messages are not returned.
- No database has been provisioned or connected; sync is not exposed through an HTTP endpoint or scheduled process.

## Store accounts and API (prototype)
- Owner-scoped store account service supports Shopify, Etsy, Gumroad and eBay metadata.
- PostgreSQL account repository and HS256 JWT-protected account endpoints are implemented.
- Owner identity comes from the verified JWT subject, not request payloads; foreign account status updates return 404.
- OAuth credentials are not stored in the account table.
- Production identity-provider integration, database provisioning, rate limiting, database-level audit immutability controls and security review remain outstanding. Approval lifecycle audit events are now recorded transactionally and exposed through an owner-scoped API.

## PostgreSQL task queue (prototype)
- `PostgresTaskQueue` uses `FOR UPDATE SKIP LOCKED` for concurrent claims.
- Includes bounded retries, delayed jobs, expired-lease recovery, lease renewal and lease-token fencing.
- Migration is `migrations/002_task_queue.sql`.
- Unit tests and an isolated-schema PostgreSQL integration test cover persistence, claims, lease-expiry recovery, stale-token fencing, completion, and owner-scoped cancellation, dead-letter visibility and safe retry of failed read-only research jobs. CI provisions PostgreSQL 16 for these tests.

## Worker runtime (library prototype)
- Added an explicit task-handler allow-list and a polling worker that consumes the queue.
- Renews active leases in a heartbeat thread; refuses stale completion after lease renewal fails.
- Unknown task types fail safely. An explicit `register_approved` path requires a durable approval repository, exact handler/action-type match, owner-bound payload digest, and atomic single-use consumption before a side-effect callback. The runnable process still registers only read-only `research.prepare`.
- Unit tests cover registered handler execution, unknown task rejection, side-effect handler rejection and empty queues.
- A runnable single-process worker entry point is available as `python -m app.worker.process` or `ai-commerce-worker`; it opens a PostgreSQL connection pool, handles SIGTERM/SIGINT gracefully, and currently allow-lists only `research.prepare` (validation/acknowledgement only, no external research). It processes one job at a time. The API now exposes owner-scoped enqueue, status and queued-job cancellation for the allow-listed `research.prepare` task. Scheduled sync, health/metrics endpoints, and Railway worker service remain outstanding. An owner-scoped failed-job view (`GET /v1/jobs/failed`) exposes terminal failures. `POST /v1/jobs/{job_id}/retry` can requeue only failed `research.prepare` jobs owned by the caller; it cannot retry other task types. The approval-gated handler path is a library capability, not an enabled live mutation workflow.

## Not implemented / operational limits
- No production PostgreSQL instance has been provisioned. PostgreSQL 16 integration tests run in ephemeral CI; production migration execution remains outstanding.
- No production identity provider or live OAuth callback routes.
- No worker process is deployed; no live store credentials are connected.
- Supplier, SKU, inventory, listing and order mutation workflows; webhook ingestion; UI; end-to-end sandbox tests remain outstanding.
- No listing, purchase, order mutation, refund or other live marketplace action has been performed. Spending and sensitive actions remain approval-gated.


## Approval engine and audit trail (prototype)
- Durable PostgreSQL approvals bind owner, action type and canonical JSON payload digest; decisions and consumption are single-use and expiry-checked.
- Worker library supports approval-gated side-effect handler registration, but no side-effect handler is enabled in the runnable worker.
- Migration 004 adds transactional audit events for proposal, approval/rejection and executor consumption; `GET /v1/approval-events` is owner-scoped.
- Audit rows are append-only by application convention only; database permissions and external tamper-evident log shipping are not configured.
- Approval and task queue lifecycle integration tests run against PostgreSQL 16 in GitHub Actions using isolated temporary schemas.
