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

## Not implemented yet
- Gumroad read-only adapter and OAuth/token handling if supported by its current API model.
- eBay OAuth routes and callback (kept last in connector order).
- Production database models and migrations.
- Supplier, SKU, inventory, listing, and order persistence.
- Webhook ingestion and idempotency.
- UI, deployment, and end-to-end sandbox tests.

## Current operational state
All marketplace adapters remain prototypes. No live store is connected. No listing, purchase, order mutation, refund, or other live marketplace action has been performed. Financial spending and sensitive actions remain approval-gated.
