# Shopify connector

## Implemented

The first Shopify adapter uses the Admin GraphQL API and exposes read-only product, order, and sales-summary reads. The sales summary is derived from order financial totals; it is not a separate Shopify sales-reporting API. Results are normalized into the shared `StoreRecord` envelope.

The adapter uses an injectable transport for deterministic tests and a standard-library HTTPS transport by default. Requests are bounded to 1–100 records and follow GraphQL `pageInfo` cursors until the requested limit is reached. A missing or repeated cursor fails closed. Transient network failures and HTTP 429/5xx responses receive at most two bounded retries with exponential backoff (or a capped numeric `Retry-After` delay); permanent errors are not retried. GraphQL errors are sanitized; access tokens and response headers are never included in raised errors. No mutation operations exist in this adapter.


## OAuth and token lifecycle

`app.integrations.shopify.oauth` provides a least-privilege authorization URL builder (only `read_products` and `read_orders`), high-entropy CSRF state generation, callback HMAC validation, strict shop-domain validation, authorization-code exchange, and expiring offline refresh-token exchange. The authorization URL requires an HTTPS redirect URI. Authorization-code requests set `expiring=1` and the client validates the expiry and refresh fields returned by Shopify.

`ShopifyTokenLifecycle` now verifies callback HMAC and session state, exchanges the authorization code, validates that the granted permissions are exactly within the approved read-only scope set, and only then persists the encrypted token pair. Refresh-token rotation is also scope-checked before replacing the stored pair. It returns only non-secret status metadata. The callback host must consume the server-side state exactly once after successful verification; this repository provides the verification/orchestration service, not an HTTP route or session backend. The hosting application must store the state in a server-side session, compare it on callback, and consume it once. `EncryptedShopifyTokenStore` now encrypts token bundles using Fernet before writing them to a local SQLite prototype and supports atomic per-shop replacement during token rotation. The encryption key must be held outside the database in a secret manager or protected environment variable. This is not yet a production token service: deployment-grade secret management, multi-instance coordination, automatic refresh scheduling, and callback routes remain outstanding. Never log token responses.

## Configuration

Set these values in a local `.env` or deployment secret manager (never commit real credentials):

- `SHOPIFY_SHOP_DOMAIN`: store's `*.myshopify.com` domain
- `SHOPIFY_ACCESS_TOKEN`: Admin API access token
- `SHOPIFY_API_VERSION`: defaults to `2026-10`
- `SHOPIFY_SCOPES`: space-separated granted scopes; request only `read_products` and/or `read_orders` as needed
- `SHOPIFY_CLIENT_ID` and `SHOPIFY_CLIENT_SECRET`: OAuth app credentials; secret stays server-side
- `SHOPIFY_TOKEN_ENCRYPTION_KEY`: Fernet key stored separately from the SQLite token database

Shopify requires the token to be sent in the `X-Shopify-Access-Token` header. The merchant must grant the corresponding scopes. Orders are limited by Shopify to the most recent 60 days unless the app separately receives `read_all_orders` access; this connector does not request that scope.

## Not yet production-ready

This phase does not implement the Shopify OAuth install/callback routes, automatic token refresh scheduling, webhooks, adaptive GraphQL throttle-cost scheduling, or live-account verification. Encrypted token storage is currently a local SQLite prototype, not a distributed production token service. It does not connect to any store by itself. The adapter is read-only and must not be used as evidence of a live store connection until credentials and scopes are configured by the user.


## Runtime registration

The production API runtime registers the Shopify adapter automatically. With no
Shopify environment configuration it reports `not_configured` to the read-only
control-plane connector inventory; with a valid shop domain, access token, and
at least one approved read scope it reports `ready`. This is configuration
readiness only, not a live credential check. Registry construction performs no
network request and does not connect to or modify a merchant store.
