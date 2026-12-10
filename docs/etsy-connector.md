# Etsy connector

## Implemented read-only adapter

The first Etsy adapter uses Open API v3 and the shared StoreConnector interface. It reads shop listings as products and shop receipts as orders and derived sales summaries. It has no listing mutation, order mutation, refund, or payment methods.

- Every request sends x-api-key as keystring:shared_secret.
- Scoped endpoints also send Authorization: Bearer <user_id>.<oauth_token>.
- Products require listings_r.
- Orders and sales summaries require transactions_r.
- Pagination uses Etsy's limit and offset parameters, with a maximum page size of 100 and bounded result limits.
- Transient network failures and HTTP 429/5xx receive at most two bounded retries. Permanent errors are not retried.
- API errors are sanitized; credentials and response headers are not included in raised messages.

The configured ETSY_SHOP_ID is the numeric shop ID. It is not inferred from an account name.

## Required configuration

Set these values in local .env or a deployment secret manager; never commit real credentials:

- ETSY_API_KEYSTRING
- ETSY_SHARED_SECRET
- ETSY_ACCESS_TOKEN (OAuth token including Etsy's numeric user ID prefix)
- ETSY_SHOP_ID (numeric shop ID)
- ETSY_SCOPES (space-separated granted scopes, normally listings_r transactions_r)

## OAuth requirements and remaining work

Etsy's current Open API v3 OAuth authorization-code flow requires PKCE with S256, a 43–128 character verifier, an HTTPS redirect URI, and recommends a high-entropy one-time state value. The API key is required on every request; OAuth is additionally required for private/scoped endpoints. Access tokens expire after 3600 seconds in the documented example and a refresh token is supplied. The refresh token has a longer functional lifetime (documented as 90 days).

This repository phase does not yet implement Etsy OAuth URL/PKCE helpers, callback/session handling, encrypted Etsy token storage, automatic refresh scheduling, webhook ingestion, or live-account verification. No Etsy account is connected. No write scopes are requested by this adapter.

## Official references

- https://developers.etsy.com/documentation/essentials/oauth2/
- https://developers.etsy.com/documentation/reference
- https://developers.etsy.com/documentation/essentials/urlsyntax/
- https://developers.etsy.com/documentation/essentials/requests/
- https://developers.etsy.com/documentation/essentials/rate-limits/
