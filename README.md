# AI Commerce OS

A modular commerce operations platform designed to connect sales channels, suppliers, inventory, orders, analytics, and AI-assisted workflows.

## Operating principles

- **Approval first:** no paid action, purchase, refund, listing publication, account deletion, or other sensitive operation runs without explicit user approval.
- **Policy compliant:** integrations must respect marketplace terms, seller policies, consumer law, and applicable tax requirements.
- **Auditability:** every proposed and executed action should have an actor, timestamp, status, approval record, and external reference where available.
- **Fail safely:** missing credentials, uncertain stock, policy uncertainty, or API errors stop execution rather than guessing.

## Initial scope: eBay Hybrid

Supported sourcing lanes:
1. Wholesale suppliers.
2. Owned inventory.

Excluded:
- Retail-arbitrage dropshipping (buying from another retailer after an eBay sale and shipping directly to the buyer).
- Any product category or fulfilment method prohibited by eBay policy or applicable law.

Digital products are optional and must be enabled only after category and policy eligibility are verified.

## Architecture

- `app/core/`: configuration, domain models, approval and audit primitives.
- `app/integrations/ebay/`: eBay API boundary (OAuth, client, service layer).
- `app/services/`: channel-independent commerce workflows.
- `tests/`: automated tests.
- `docs/`: architecture, setup, and operational runbooks.

## Current status

This repository is being initialized. The eBay integration is **not connected to a live seller account**. Production OAuth credentials, callback URL registration, database persistence, API permission review, and end-to-end tests remain prerequisites.

The API also provides an initial **read-only AI Future OS service bridge**:
- `GET /v1/integration/accounts` returns only the authenticated tenant's registered store accounts.
- `GET /v1/integration/connectors` returns connector readiness metadata.
- Both endpoints require a dedicated HS256 service JWT, separate from user JWTs and the legacy static API token.
- The token must contain `sub` (immutable tenant ID), `iss`, `aud`, `exp`, and the `commerce:accounts:read` scope.
- The API verifies issuer, audience, signature, expiry, and scope. No tenant ID is accepted from query parameters or request bodies.
- The bridge is read-only. It does not create accounts, change status, enqueue jobs, publish listings, or spend money.

Set `AI_COMMERCE_SERVICE_JWT_SECRET` (at least 32 bytes), `AI_COMMERCE_SERVICE_JWT_ISSUER`, and `AI_COMMERCE_SERVICE_JWT_AUDIENCE` in the deployment secret manager before using the bridge. Use a different random secret from `AI_COMMERCE_JWT_SECRET`. Never commit real secrets.

## Development

Python 3.11+.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

Copy `.env.example` to `.env` for local development. Never commit real credentials.
