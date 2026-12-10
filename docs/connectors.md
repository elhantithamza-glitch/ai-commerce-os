# Commerce connectors

## Current scope

This phase adds a platform-neutral, read-only adapter contract and an explicit registry. The contract exposes only product, order, and sales reads. There are deliberately no publish, edit, purchase, refund, payout, or delete methods.

Supported platform names planned for adapters: eBay, Shopify, Etsy, and Gumroad. This commit does not implement live API calls for those platforms and does not connect any store account. The test adapter is an in-memory fake used only to verify the contract.

## Safety rules

- A connector must be explicitly registered; unknown platforms are rejected.
- Only connectors reporting READY can be retrieved for use.
- Adapters declare their granted read scopes using ReadScope.
- Each read request is expected to enforce a bounded page size (1–100).
- Credentials belong in a local environment file or deployment secret manager, never source control.
- Write operations must be introduced separately through the approval system and must require an explicit ActionRequest approval. They are out of scope here.

## Next implementation steps

1. Add provider-specific OAuth/token lifecycle with least-privilege scopes.
2. Implement read-only adapters, starting with eBay and Shopify, with pagination and rate-limit handling.
3. Add normalized product/order/sales mapping and redact personal data from logs.
4. Add contract tests against recorded, sanitized fixtures before any live account connection.
5. Add an explicit user-controlled connection flow and encrypted token storage before production use.

## Production status

This is an architecture prototype. No live store data is retrieved, no OAuth callback is deployed, and no tokens are stored. SQLite remains a local prototype for memory and queue; distributed production infrastructure is separate work.
