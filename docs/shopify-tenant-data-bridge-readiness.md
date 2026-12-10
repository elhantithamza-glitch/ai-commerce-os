# Shopify tenant-scoped data bridge: readiness and implementation plan

## Current verified state

- The runtime registers one Shopify connector from environment configuration.
- `ShopifyConfig.from_env()` reads a single `SHOPIFY_SHOP_DOMAIN`, `SHOPIFY_ACCESS_TOKEN`, and `SHOPIFY_SCOPES` set.
- The connector exposes read-only `list_products`, `list_orders`, and `list_sales` methods with bounded limits and cursor pagination.
- The encrypted token-store prototype is SQLite-backed and keyed by shop domain. It does not currently bind a shop credential record to an AI Commerce OS account or tenant.
- The service bridge currently exposes account inventory and connector status. Its service JWT scope is `commerce:accounts:read`; it does not authorize product, order, or sales data.
- The existing Shopify token lifecycle validates least-privilege read scopes and rotates expiring token pairs, but callback state/session persistence and tenant ownership resolution are not wired into the production API runtime.

## Safety conclusion

Do not expose Shopify product, order, or sales records through a tenant-authenticated endpoint yet. A single environment-configured connector is not sufficient to prove that the authenticated tenant owns the Shopify shop whose token is being used. Returning data before that binding exists could disclose one merchant's data to another tenant.

The current status value `ready` means configuration and required scopes are present; it is not a live credential check and is not proof of tenant ownership.

## Required architecture before data endpoints

1. **Explicit account binding**
   - Resolve the authenticated service-JWT subject to an AI Commerce OS tenant.
   - Resolve a requested account ID only within that tenant.
   - Persist a unique binding between the commerce account and validated Shopify shop domain.
   - Never accept tenant ID, owner ID, or shop domain as an authority supplied by an untrusted request body.

2. **Tenant-aware credential resolution**
   - Replace the production dependency on one global Shopify token with a credential-provider interface that takes a server-verified tenant and account identity.
   - Fetch the encrypted token pair only after ownership checks.
   - Keep encryption keys outside the database and logs.
   - Use a production shared database/KMS-backed store before multi-instance deployment; do not rely on a local SQLite file for horizontally scaled production.

3. **OAuth callback lifecycle**
   - Persist one-time OAuth state server-side with a short expiry and bind it to the initiating tenant/account and shop.
   - Verify callback HMAC, state, shop domain, and the exact approved read-only scopes.
   - Consume state exactly once; reject replay, expired state, mismatched tenant/account, and mismatched shop.
   - Store credentials only after all checks pass. Never return tokens from API responses.

4. **Narrow service scopes**
   - Keep `commerce:accounts:read` for account inventory.
   - Introduce separate least-privilege service scopes for `commerce:products:read`, `commerce:orders:read`, and `commerce:sales:read`.
   - Require the matching scope on each endpoint; do not broaden the existing account scope.
   - Bound page limits and preserve sanitized connector errors.

5. **Read-only data endpoints**
   - Add tenant/account-scoped GET endpoints for products, orders, and sales.
   - Resolve the connector from the verified account binding, not a process-global singleton.
   - Return normalized records and pagination metadata; do not expose access tokens, refresh tokens, raw headers, or internal credential records.
   - Keep all write, publish, refund, fulfillment, and financial actions out of this bridge.

## Acceptance tests

- Tenant A cannot list, infer, or retrieve Tenant B's Shopify account or records.
- A valid account JWT without the matching data scope receives 403.
- Missing account binding or missing credentials fails closed without attempting a Shopify request.
- A token stored for one shop cannot be resolved for another tenant/account.
- OAuth state is single-use, expires, and is bound to the initiating tenant/account.
- Wrong shop domain, invalid callback HMAC, unapproved scopes, and replayed callbacks are rejected.
- Product/order/sales limits are validated and pagination cannot loop on repeated cursors.
- Responses and logs never contain access or refresh tokens.
- No write-capable Shopify operation is reachable through the service bridge.

## Next implementation sequence

1. Add tenant/account-to-shop binding persistence and repository tests.
2. Add a tenant-aware credential-provider abstraction and production storage adapter.
3. Wire one-time OAuth state storage and callback routes.
4. Add separate service-JWT data scopes and negative authorization tests.
5. Add read-only products/orders/sales endpoints and contract tests.
6. Only after all tests pass, prepare a separate reviewed deployment change. Live OAuth and production secret configuration remain a distinct, explicitly approved step.
