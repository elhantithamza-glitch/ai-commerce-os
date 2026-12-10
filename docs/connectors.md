# Commerce connectors

## Implementation order

1. Shopify (first adapter implemented; read-only prototype).
2. Etsy (read-only adapter and encrypted OAuth token lifecycle prototype implemented).
3. Gumroad (read-only adapter and encrypted token vault prototype implemented).
4. eBay (read-only OAuth token lifecycle prototype now implemented; intentionally last, per project decision).

## Current scope

The platform-neutral adapter contract and explicit registry expose product, order, and sales reads only. There are deliberately no publish, edit, purchase, refund, payout, or delete methods. Shopify, Etsy, and Gumroad have read-only provider adapters. eBay's OAuth lifecycle is now prototyped; marketplace data adapter remains the next eBay task.

## Safety rules

- A connector must be explicitly registered; unknown platforms are rejected.
- Only connectors reporting READY can be retrieved for use.
- Adapters declare their granted read scopes using ReadScope.
- Each read request enforces a bounded page size (1–100).
- Credentials belong in a local environment file or deployment secret manager, never source control.
- Write operations must be introduced separately through the approval system and require an explicit ActionRequest approval. They are out of scope here.

## Production status

Shopify has read-only product/order/sales reads, OAuth callback verification and scope checks, encrypted local token storage, cursor pagination, and bounded transient retries; production HTTP routes, server-side session storage, scheduled token refresh, distributed secret/token infrastructure, and live-account verification remain outstanding. Etsy has read-only listing/receipt/sales reads, offset pagination, bounded transient retries, PKCE authorization URL and token exchange helpers, and callback state verification; HTTP callback/session routes, encrypted token storage, scheduled refresh, and live-account verification remain outstanding. Neither platform is connected to a live store. No store account has been connected and no store data has been accessed. SQLite remains a local prototype for memory and queue; distributed production infrastructure is separate work.


## Gumroad

A read-only API v2 adapter now reads the authenticated seller's products (view_profile) and sales (view_sales). Sales are exposed as both order and sale records through opaque page_key pagination. Requests use an Authorization Bearer header; transient network, HTTP 429 and 5xx failures receive bounded retries. No product edits, publishing, refunds, or other write methods are exposed. An encrypted local SQLite vault stores the seller-generated long-lived token; the encryption key must remain outside the database. This is a prototype and no live Gumroad account is connected.


## eBay (OAuth foundation)

The eBay adapter foundation now validates only the approved read-only Inventory and Fulfillment scopes, creates environment-specific authorization URLs, verifies signed/expiring state and callback state, exchanges authorization codes, refreshes user tokens, and stores token bundles in an encrypted local SQLite vault. No inventory or order endpoints are wired yet, no live eBay account is connected, and production callback/session routes and refresh scheduling remain outstanding. See the official [eBay OAuth authorization guidance](https://developer.ebay.com/develop/guides/sell/authorization) and [OAuth credentials guide](https://developer.ebay.com/api-docs/static/oauth-credentials.html).
