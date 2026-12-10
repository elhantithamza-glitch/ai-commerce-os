# Etsy connector

## Implemented read-only adapter

The Etsy adapter uses Open API v3 and the shared StoreConnector interface. It reads shop listings as products and shop receipts as orders and derived sales summaries. It has no listing mutation, order mutation, refund, or payment methods.

- Every request sends x-api-key as keystring:shared_secret.
- Scoped endpoints also send Authorization: Bearer <user_id>.<oauth_token>.
- Products require listings_r.
- Orders and sales summaries require transactions_r.
- Pagination uses Etsy's limit and offset parameters, with a maximum page size of 100 and bounded result limits.
- Transient network failures and HTTP 429/5xx receive bounded retries.
- API errors are sanitized; credentials and response headers are not included in raised messages.
- ETSY_SHOP_ID is a numeric shop ID; it is never inferred from an account name.

## OAuth and encrypted token lifecycle

The repository includes PKCE S256 verifier/challenge generation, a read-only authorization URL builder, state verification, authorization-code exchange, and refresh-token exchange. The lifecycle service verifies callback state, validates the granted read-only scopes, then persists the token pair in an encrypted SQLite vault. Refresh replaces the access/refresh pair together after Etsy issues a rotated pair. Public lifecycle responses contain status metadata only, never token values.

Required scopes for the complete connector are listings_r and transactions_r. shops_r is an optional permitted read-only scope. Write scopes are rejected.

## Required configuration

Keep credentials and encryption keys in local .env or a deployment secret manager; never commit real values:

- ETSY_API_KEYSTRING
- ETSY_SHARED_SECRET
- ETSY_SHOP_ID (numeric shop ID)
- ETSY_SCOPES (space-separated granted scopes)
- ETSY_TOKEN_ENCRYPTION_KEY (Fernet key, outside the token database)
- OAuth client ID, redirect URI, and server-side one-time state/PKCE verifier storage supplied by the host application

The vault is a local SQLite prototype. The host application must securely persist and consume OAuth state and the PKCE verifier once. HTTP callback/session routes, automatic refresh scheduling, production secret management, distributed token storage, webhook ingestion, and live-account verification remain outstanding. Concurrent refresh coordination and operational recovery also need production hardening. No Etsy account is connected.

## Official references

- https://developers.etsy.com/documentation/essentials/oauth2/
- https://developers.etsy.com/documentation/reference
- https://developers.etsy.com/documentation/essentials/urlsyntax/
- https://developers.etsy.com/documentation/essentials/requests/
- https://developers.etsy.com/documentation/essentials/rate-limits/
