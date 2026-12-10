# PostgreSQL integration tests

The GitHub Actions `tests` workflow starts an ephemeral PostgreSQL 16 service and sets `TEST_DATABASE_URL`. Integration tests create uniquely named schemas and drop them in `finally` blocks, keeping test objects isolated from one another.

## Approval lifecycle
`tests/test_approvals_postgres_integration.py` applies migration 003 and checks owner isolation, one-time decisions, exact action-type and payload binding, successful consumption, and replay rejection.

## Task queue lifecycle
`tests/test_postgres_queue_integration.py` applies migration 002 and checks persistence, claims, retry after lease expiry, lease-token fencing against stale completion, successful completion, and owner-scoped cancellation.

Run locally with `TEST_DATABASE_URL` pointing to a disposable PostgreSQL database:

```bash
TEST_DATABASE_URL=postgresql://... pytest -q tests/test_approvals_postgres_integration.py tests/test_postgres_queue_integration.py
```

Each test creates and removes its own schema. Use a dedicated test database, never a production database.
