# Shopify tenant-scoped data bridge: readiness and implementation plan

## Current verified state

- The runtime registers one Shopify connector from environment configuration.
- The connector exposes read-only `list_products`, `list_orders`, and `list_sales` methods with bounded limits and cursor pagination.
- The encrypted token-store prototype is SQLite-backed and keyed by shop domain; it is not yet a production tenant credential store.
- The service bridge exposes owner-scoped account inventory and connector status. Its existing account scope does not authorize product, order, or sales data.
- The existing Shopify token lifecycle validates least-privilege read scopes and rotates expiring token pairs, but callback state/session persistence and tenant ownership resolution are not wired into the production API runtime.

## Safety conclusion

Do not expose Shopify product, order, or sales records through a tenant-authenticated endpoint until the authenticated tenant is bound to a verified Shopify shop and its own credential record. A process-global token is not sufficient evidence of tenant ownership.

A connector `ready` status means configuration and required scopes are present; it is not a live credential check and is not proof of tenant ownership.

## Tenant binding and connector resolution foundations (feature branch)

- Migration `005_shopify_account_bindings.sql` adds an owner/account-scoped Shopify binding table.
- A composite foreign key ensures the binding owner and account belong together.
- Each Shopify shop domain can be bound only once.
- Shop domains are normalized and validated as `*.myshopify.com`.
- Pending bindings are not returned by the verified-binding resolver and must not be used to resolve credentials.
- The binding table contains no OAuth access or refresh tokens.
- `ShopifyTenantConnectorFactory` resolves credentials only after a verified owner/account binding, rejects missing credentials and rejects any write-capable or incomplete scopes.

These are internal foundations only. They do not verify ownership, mark bindings verified, add callback routes, or expose merchant data. The local SQLite token vault remains a prototype, not a multi-instance production credential service.

## Required next implementation sequence

1. Apply and test migration 005 against PostgreSQL 16.
2. Replace the local SQLite vault with a shared encrypted credential provider backed by deployment-grade secret management/KMS.
3. Persist one-time OAuth state bound to tenant, account, and shop; verify callback HMAC, state, shop domain, and exact approved read scopes.
4. Mark a binding verified only after successful OAuth callback validation and durable credential storage.
5. Add separate service JWT scopes for products, orders, and sales.
6. Add read-only owner/account-scoped GET endpoints and cross-tenant negative tests.
7. Only after tests pass, prepare a separate reviewed deployment change. Live OAuth and production secret configuration remain separate approved steps.

## Acceptance tests

- Tenant A cannot list, infer, or retrieve Tenant B's Shopify account or records.
- A valid service JWT without the matching data scope receives 403.
- Missing account binding or credentials fails closed without attempting a Shopify request.
- A token stored for one shop cannot be resolved for another tenant/account.
- OAuth state is single-use, expires, and is bound to the initiating tenant/account.
- Wrong shop domain, invalid callback HMAC, unapproved scopes, and replayed callbacks are rejected.
- Product/order/sales limits are validated and pagination cannot loop on repeated cursors.
- Responses and logs never contain access or refresh tokens.
- No write-capable Shopify operation is reachable through the service bridge.
