# Implementation status

## Initialized
- Python package and development configuration.
- Environment template with blank credentials and sandbox defaults.
- Approval request primitive with explicit approver identity.
- Sourcing-lane guardrails for wholesale, owned inventory, and gated digital products.
- eBay environment configuration validation.
- Unit tests for approval, sourcing, and configuration.

## Shopify integration (prototype)
- Read-only Admin GraphQL adapter for products, orders, and derived sales summaries.
- Cursor pagination with bounded retries for transient network, HTTP 429, and HTTP 5xx failures.
- OAuth authorization URL builder restricted to approved read-only scopes.
- Callback HMAC/state verification and granted-scope enforcement in a lifecycle service.
- Encrypted local SQLite token vault with token-pair rotation.
- Not yet implemented: HTTP install/callback routes, server-side one-time state/session storage, automatic refresh scheduler, production secret management, distributed token storage, webhooks, and live-store verification.
- No live Shopify store is connected.

## Etsy integration (prototype)
- Read-only Open API v3 adapter for shop listings, receipts/orders, and derived sales summaries.
- API key plus OAuth bearer token headers; listings_r and transactions_r permissions.
- Offset pagination and bounded retries for transient network, HTTP 429, and HTTP 5xx failures.
- OAuth PKCE S256, read-only authorization URL, callback state verification, authorization-code exchange, and refresh-token exchange.
- Encrypted local SQLite token vault and lifecycle service for callback validation, scope enforcement, and atomic token-pair replacement after refresh rotation.
- Not yet implemented: HTTP callback/session routes, server-side one-time state/PKCE verifier persistence, automatic refresh scheduler, production secret management, distributed token storage, webhook ingestion, concurrency/recovery hardening, and live-account verification.
- No live Etsy account is connected.

## Gumroad integration (prototype)
- Read-only API v2 adapter for the authenticated seller's products and sales.
- Products require view_profile; sales/orders require view_sales.
- Sales use opaque page_key cursor pagination, support date/product filters, and requests use Authorization Bearer headers with bounded retries.
- Connector configuration can retrieve tokens directly from the encrypted SQLite vault; plaintext environment-token support remains for local development only.
- No product edits, publishing, refunds, or other write methods are exposed.
- Gumroad access tokens are seller-generated long-lived secrets; encrypted local SQLite token storage is implemented. Live-account verification and production secret management remain outstanding.
- No live Gumroad account is connected.

## eBay integration (OAuth foundation; read-only)
- Environment-specific OAuth authorization URL and signed, expiring CSRF state helpers.
- Authorization-code exchange and refresh-token exchange using eBay's Basic client authentication.
- Strict allow-list for read-only Inventory and Fulfillment scopes; write scopes are rejected.
- Encrypted local SQLite token vault and lifecycle service for callback validation and access-token refresh.
- Read-only Sell Inventory API SKU reads and Sell Fulfillment API order reads; sales are derived from order records.
- Separate read scopes for Inventory and Fulfillment, bounded pagination, transient retries, and no write methods.
- Not yet implemented: production callback/session routes, scheduled refresh, live-account verification, and distributed secret management.
- No live eBay account is connected.

## Unified read-only sync foundation (prototype)
- Platform-independent sync service calls the registered Shopify, Etsy, Gumroad, and eBay adapters for products, orders, and sales.
- PostgreSQL initial schema for store accounts, normalized commerce records, and sync runs is available in migrations/001_initial.sql.
- PostgreSQL repository uses idempotent upserts keyed by account, record type, and external ID; connection pooling and migration execution remain deployment responsibilities.
- Sync failures are isolated per data type and raw exception messages are not returned, reducing accidental credential leakage.
- Unit tests cover successful sync, idempotent repeat sync, input validation, and sanitized failures.
- This layer is not yet exposed through an HTTP API or scheduled worker; no database has been provisioned or connected.

## Store account management foundation (prototype)
- Owner-scoped store account service supports Shopify, Etsy, Gumroad, and eBay account metadata.
- PostgreSQL repository supports create, list-by-owner, and status update with owner predicate in the SQL update.
- Access tokens are not stored in the store_accounts table; credential_ref is only a reference to a separate secret vault.
- Account ownership is enforced in the service/repository layer. A production identity provider and authenticated user-to-owner mapping are still required before exposing account CRUD through HTTP.
- Tests cover platform validation, owner isolation, and safe pending initial status.

## Authenticated account API foundation (prototype)
- HS256 JWT verification uses the standard library, validates signature, subject, expiration, and optional issuer/audience claims.
- Account list/create/status endpoints derive owner identity only from the verified JWT subject; no owner_id is accepted from request payloads.
- Foreign account status updates return 404, avoiding cross-owner disclosure.
- API accepts only account metadata; OAuth credentials remain outside this API.
- Deployment must configure AI_COMMERCE_JWT_SECRET (at least 32 bytes) and preferably issuer/audience. An external identity provider/token issuer is not yet integrated.
- PostgreSQL account repository, account service, connection-pool runtime factory, and migration-first deployment instructions are implemented as prototypes.
- Production database provisioning, identity-provider integration, live connection verification, rate limiting, and audit logging remain outstanding.
- Account API is not ready for public production exposure until identity-provider integration, rate limiting, audit logging, and deployment security review are complete.

## PostgreSQL runtime wiring (prototype)
- Added a PostgreSQL connection pool runtime factory and dependency on psycopg 3 with pool support.
- The account API can use the owner-scoped PostgreSQL repository through the runtime factory.
- Deployment instructions document migration-before-start and the Uvicorn factory command.
- The runtime does not auto-run migrations, issue JWTs, connect real commerce stores, or deploy itself to Railway.
- Railway service creation, database provisioning, secret configuration, and production verification remain pending.

## PostgreSQL task queue (prototype)\n- Added a PostgreSQL queue adapter with concurrent claims using `FOR UPDATE SKIP LOCKED`.\n- Includes bounded retries, delayed jobs, expired-lease recovery, lease renewal, and lease-token fencing for completion/failure.\n- Added migration `002_task_queue.sql` and focused unit tests for claim selection and lease validation.\n- Not yet connected to an API endpoint, worker process, scheduler, or Railway deployment; real-PostgreSQL integration tests remain outstanding.\n\n## Not implemented yet
- Gumroad OAuth consent/callback orchestration and live-account verification.
- Production database provisioning and verified migration execution against a live PostgreSQL instance.
- Supplier, SKU, inventory, listing, and order persistence.
- Webhook ingestion and idempotency.
- UI, deployment, and end-to-end sandbox tests.

## Current operational state
All marketplace adapters remain prototypes. No live store is connected. No listing, purchase, order mutation, refund, or other live marketplace action has been performed. Financial spending and sensitive actions remain approval-gated.
