# Commerce connectors

## Implementation order

1. Shopify (first adapter implemented; read-only prototype).
2. Etsy.
3. Gumroad.
4. eBay (intentionally last, per project decision).

## Current scope

The platform-neutral adapter contract and explicit registry expose product, order, and sales reads only. There are deliberately no publish, edit, purchase, refund, payout, or delete methods. Shopify now has a first provider adapter; see [Shopify connector](shopify-connector.md). Etsy, Gumroad, and eBay remain planned adapters.

## Safety rules

- A connector must be explicitly registered; unknown platforms are rejected.
- Only connectors reporting READY can be retrieved for use.
- Adapters declare their granted read scopes using ReadScope.
- Each read request enforces a bounded page size (1–100).
- Credentials belong in a local environment file or deployment secret manager, never source control.
- Write operations must be introduced separately through the approval system and require an explicit ActionRequest approval. They are out of scope here.

## Production status

The Shopify adapter is an integration prototype, not a live store connection. OAuth install/callback, encrypted token storage, pagination, rate-limit backoff, and live-account verification remain outstanding. No store account has been connected and no store data has been accessed. SQLite remains a local prototype for memory and queue; distributed production infrastructure is separate work.
