# Deployment foundation

## API runtime
- Apply migrations 001 through 004 in order: `001_initial.sql`, `002_task_queue.sql`, `003_action_approvals.sql`, then `004_approval_events.sql`.
- Configure `DATABASE_URL`, `AI_COMMERCE_JWT_SECRET` (at least 32 random bytes), and an identity provider issuing HS256 JWTs with `sub` and `exp`.
- Configure `AI_COMMERCE_JWT_ISSUER` and `AI_COMMERCE_JWT_AUDIENCE` to match the issuer and audience when available.
- Start with `uvicorn app.api.runtime:create_runtime_app --factory --host 0.0.0.0 --port $PORT`.

## Worker process
- Apply migrations 001 through 004 before starting a worker.
- Configure `DATABASE_URL` for the same PostgreSQL database used by the API.
- Start the worker with `python -m app.worker.process`.
- Optional settings: `WORKER_LEASE_SECONDS` (default 120, minimum 3), `WORKER_POLL_INTERVAL` (default 1 second), and `LOG_LEVEL` (default INFO).
- SIGTERM and SIGINT request graceful shutdown after the current task; the connection pool closes on exit.
- The current allow-list includes only `research.prepare`. It validates a query and records that the request is prepared; it does not perform external research or call an AI model.
- The worker has an approval-gated registration path for future side-effecting handlers, but its runnable process still enables only `research.prepare`; no store mutations are enabled.
- This is a single-process, single-job-at-a-time worker. Concurrency scaling and health/metrics endpoints remain outstanding. Terminal failed jobs are exposed through an owner-scoped dead-letter view.
- Do not put access tokens, payment details, or other secrets in job payloads.

## Task API
- `POST /v1/jobs` enqueues only `research.prepare` and returns HTTP 202.
- `GET /v1/jobs/{job_id}` returns status only to the owning JWT subject.
- `POST /v1/jobs/{job_id}/cancel` cancels only queued jobs owned by the caller.
- `GET /v1/jobs/failed?limit=100` lists terminal failed jobs for the authenticated owner.\n- `POST /v1/jobs/{job_id}/retry` requeues only an owner-owned terminal `research.prepare` failure; it resets attempts and clears the previous result/error. Other task types and non-failed jobs cannot be retried through this route.
- The API runtime and worker share the same PostgreSQL queue. The task is validation/acknowledgement only; it does not run external research.

## Approval engine
- See [approvals.md](approvals.md) for owner-scoped approval endpoints, single-use payload-bound approvals, and the audit history endpoint.
- Approval events are written in the same database transaction as proposal, decision, and consumption changes.
- Approval records do not themselves execute actions. No live store mutation handler is enabled.

## Security boundaries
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
