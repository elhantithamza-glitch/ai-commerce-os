# Shopify connector

## Implemented

The first Shopify adapter uses the Admin GraphQL API and exposes read-only product, order, and sales-summary reads. The sales summary is derived from order financial totals; it is not a separate Shopify sales-reporting API. Results are normalized into the shared `StoreRecord` envelope.

The adapter uses an injectable transport for deterministic tests and a standard-library HTTPS transport by default. Requests are bounded to 1–100 records and follow GraphQL `pageInfo` cursors until the requested limit is reached. A missing or repeated cursor fails closed. GraphQL errors are sanitized; access tokens and response headers are never included in raised errors. No mutation operations exist in this adapter.


## OAuth and token lifecycle

`app.integrations.shopify.oauth` provides high-entropy CSRF state generation, callback HMAC validation, strict shop-domain validation, authorization-code exchange, and expiring offline refresh-token exchange. Authorization-code requests set `expiring=1` and the client validates the expiry and refresh fields returned by Shopify.

The hosting application must store the state in a server-side session, compare it on callback, and consume it once. It must persist access and refresh tokens encrypted at rest and atomically replace both after every refresh. This repository does not yet include callback routes or encrypted token storage. Never log token responses.

## Configuration

Set these values in a local `.env` or deployment secret manager (never commit real credentials):

- `SHOPIFY_SHOP_DOMAIN`: store's `*.myshopify.com` domain
- `SHOPIFY_ACCESS_TOKEN`: Admin API access token
- `SHOPIFY_API_VERSION`: defaults to `2026-10`
- `SHOPIFY_SCOPES`: space-separated granted scopes; request only `read_products` and/or `read_orders` as needed
- `SHOPIFY_CLIENT_ID` and `SHOPIFY_CLIENT_SECRET`: OAuth app credentials; secret stays server-side

Shopify requires the token to be sent in the `X-Shopify-Access-Token` header. The merchant must grant the corresponding scopes. Orders are limited by Shopify to the most recent 60 days unless the app separately receives `read_all_orders` access; this connector does not request that scope.

## Not yet production-ready

This phase does not implement the Shopify OAuth install/callback flow, encrypted token storage, automatic token refresh, webhooks, bounded rate-limit retry/backoff, or live-account verification. It does not connect to any store by itself. The adapter is read-only and must not be used as evidence of a live store connection until credentials and scopes are configured by the user.
