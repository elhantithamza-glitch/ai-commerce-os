# Implementation status

## Initialized
- Python package and development configuration.
- Environment template with sandbox default and no credentials.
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
- Uses API key plus OAuth bearer token headers; products require listings_r and orders/sales require transactions_r.
- Offset pagination and bounded retries for transient network, HTTP 429, and HTTP 5xx failures.
- OAuth PKCE verifier/challenge, read-only authorization URL, callback state verification, authorization-code exchange, and refresh-token exchange helpers are implemented.
- Not yet implemented: HTTP callback/session routes, encrypted Etsy token persistence, automatic refresh scheduler, webhooks, and live-account verification.
- No live Etsy account is connected.

## Not implemented yet
- eBay OAuth routes and callback.
- Encrypted token persistence and refresh handling.
- eBay API client and rate-limit/retry policy.
- Database models and migrations.
- Supplier, SKU, inventory, listing, and order persistence.
- Webhook ingestion and idempotency.
- UI, deployment, and end-to-end sandbox tests.

## Current operational state
No eBay developer credentials or seller account are connected. No listing, purchase, order, refund, or other live marketplace action has been performed.
