# Implementation status

## Initialized
- Python package and development configuration.
- Environment template with sandbox default and no credentials.
- Approval request primitive with explicit approver identity.
- Sourcing-lane guardrails for wholesale, owned inventory, and gated digital products.
- eBay environment configuration validation.
- Unit tests for approval, sourcing, and configuration.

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
