# eBay Hybrid Commerce Integration

## Goal
Build one controlled workflow for two legitimate supply lanes: wholesale suppliers and inventory owned by the seller. Digital goods remain optional and require a separate eligibility check. Retail-arbitrage dropshipping is explicitly out of scope.

## System boundaries
1. **Catalog:** normalized product/SKU data, condition, identifiers, images, and category mapping.
2. **Sourcing:** supplier records, wholesale cost, lead time, minimum order quantity, and evidence of authorization; owned stock records quantity and storage location.
3. **Inventory:** available, reserved, damaged, and inbound quantities. Never publish more quantity than can be fulfilled.
4. **Listings:** draft, policy checks, approval, then publication through eBay APIs.
5. **Orders:** ingest order events, reserve stock, validate fulfilment lane, and prepare fulfilment.
6. **Approvals:** purchase orders, listing publication, price changes, refunds, labels, and financial actions require explicit owner approval.
7. **Audit:** append-only record of proposals, approvals, API calls, outcomes, and external IDs.

## Proposed order lifecycle
received -> validated -> stock_reserved -> awaiting_fulfilment_approval -> fulfilled

Exceptions move to needs_review; they must never silently proceed.

## Safety invariants
- No purchase or paid action without explicit approval.
- No listing publication without approval and a completed policy check.
- No fulfilment from an unverified or prohibited sourcing lane.
- No stock promise above available-to-sell quantity.
- No credentials in source control or logs.
- Idempotency keys are required for retryable write operations.
- API errors and ambiguous outcomes stop the workflow and create a review item.

## eBay connection plan
1. Create an eBay Developer Program account and application keys.
2. Register the exact OAuth redirect URI.
3. Request only the API scopes needed for the first release.
4. Implement OAuth authorization-code flow with state protections appropriate to the selected eBay flow.
5. Store refresh tokens encrypted in a managed secret store or encrypted database field.
6. Implement sandbox read-only smoke tests before any production write capability.
7. Add production access only after permissions, policy checks, and approval tests pass.

The repository currently contains configuration and approval primitives only. It does not yet implement OAuth, token storage, API calls, database persistence, or a live seller connection.

## Release gates
- Unit tests pass.
- OAuth state validation and token encryption are tested.
- All write endpoints enforce approval.
- Duplicate webhook delivery is idempotent.
- Sandbox order/listing tests pass.
- Production credentials and account permissions are explicitly configured by the account owner.


## OAuth token lifecycle implementation

The eBay OAuth module now includes:
- Authorization URL generation with signed, expiring state.
- Authorization-code exchange for a user access token and refresh token.
- Refresh-token exchange for a renewed user access token.
- Sandbox/production endpoint selection from validated configuration.
- Basic client authentication and form-encoded requests.

Security constraints:
- Authorization codes are runtime-only and must not be persisted.
- Access and refresh tokens must be stored only in a secret manager or encrypted database field; never log or return them to client-facing pages.
- The current implementation deliberately does not persist tokens. A secure token vault and callback route are the next integration tasks.
- Production authorization remains disabled until the owner completes eBay Developer Program setup and explicitly authorizes the application.
