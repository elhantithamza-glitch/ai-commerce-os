# Deployment foundation

## API runtime
- Apply `migrations/001_initial.sql`, `migrations/002_task_queue.sql`, and `migrations/003_action_approvals.sql`, `migrations/004_approval_events.sql` to PostgreSQL before starting the API.
- Configure `DATABASE_URL`, `AI_COMMERCE_JWT_SECRET` (at least 32 random bytes), and an identity provider issuing HS256 JWTs with `sub` and `exp`.
- Configure `AI_COMMERCE_JWT_ISSUER` and `AI_COMMERCE_JWT_AUDIENCE` to match the issuer and audience when available.
- Start with `uvicorn app.api.runtime:create_runtime_app --factory --host 0.0.0.0 --port $PORT`.

## Worker process
- Apply `migrations/001_initial.sql`, `migrations/002_task_queue.sql`, and `migrations/003_action_approvals.sql`, `migrations/004_approval_events.sql` before starting a worker.
- Configure `DATABASE_URL` for the same PostgreSQL database used by the API.
- Start the worker with `python -m app.worker.process`.
- Optional settings: `WORKER_LEASE_SECONDS` (default 120, minimum 3), `WORKER_POLL_INTERVAL` (default 1 second), and `LOG_LEVEL` (default INFO).
- SIGTERM and SIGINT request graceful shutdown after the current task; the connection pool closes on exit.
- The current allow-list includes only `research.prepare`. It validates a query and records that the request is prepared; it does not perform external research or call an AI model.
- Unknown task types fail safely. Side-effecting handlers remain rejected. Durable approval records and owner-scoped API endpoints now exist, but the worker does not yet consume approvals or execute side effects.
- This is a single-process, single-job-at-a-time worker. Concurrency scaling, health/metrics endpoints, dead-letter handling, and real-PostgreSQL integration tests remain outstanding.
- Do not put access tokens, payment details, or other secrets in job payloads.

## Approval engine\n- See [approvals.md](approvals.md) for the owner-scoped approval API and single-use payload-bound approval lifecycle.\n- Approval records do not themselves execute actions; side-effecting worker handlers remain disabled until atomic consume is integrated with an executor.\n\n## Security boundaries
- Never commit secrets or store OAuth tokens in `store_accounts`.
- Use a managed secret store, TLS, database backups, rate limiting, and audit logging.
- The API does not implement user registration, password storage, or token issuance. A trusted identity provider must issue JWTs.
- The default runtime factory has an empty connector registry; platform OAuth callback routes and credential vault lifecycle are not wired into deployment yet.
- Run migrations as a separate controlled deployment step; the API and worker do not auto-migrate.
- Do not expose publicly until identity-provider integration and security review are complete.

## Railway
Attach a PostgreSQL service, configure the variables above, and use separate start commands:
- API: `uvicorn app.api.runtime:create_runtime_app --factory --host 0.0.0.0 --port $PORT`
- Worker: `python -m app.worker.process`

This code change does not create or modify any Railway service.
