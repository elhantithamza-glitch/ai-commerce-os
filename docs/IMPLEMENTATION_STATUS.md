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

## Not implemented yet
- Gumroad OAuth consent/callback orchestration and live-account verification.
- Production database models and migrations.
- Supplier, SKU, inventory, listing, and order persistence.
- Webhook ingestion and idempotency.
- UI, deployment, and end-to-end sandbox tests.

## Current operational state
All marketplace adapters remain prototypes. No live store is connected. No listing, purchase, order mutation, refund, or other live marketplace action has been performed. Financial spending and sensitive actions remain approval-gated.
