# Deployment foundation

## API runtime
- Apply `migrations/001_initial.sql` and `migrations/002_task_queue.sql` to PostgreSQL before starting the API.
- Configure `DATABASE_URL`, `AI_COMMERCE_JWT_SECRET` (at least 32 random bytes), and an identity provider issuing HS256 JWTs with `sub` and `exp`.
- Configure `AI_COMMERCE_JWT_ISSUER` and `AI_COMMERCE_JWT_AUDIENCE` to match the issuer and audience when available.
- Start with `uvicorn app.api.runtime:create_runtime_app --factory --host 0.0.0.0 --port $PORT`.

## Worker runtime (library prototype)
- `app.worker.Worker` consumes the PostgreSQL queue through an injected queue instance and an explicit `HandlerRegistry`.
- Register only trusted, read-only handlers. Unknown task types fail safely; side-effecting handlers are rejected until durable approval records are integrated into the worker execution path.
- The worker renews leases while a handler runs and refuses to complete a job after lease renewal fails.
- The current worker is an injectable library component, not a deployable command or Railway service. A process factory, signal handling, concurrency controls, metrics, and real-PostgreSQL integration tests remain outstanding.
- Do not put access tokens, payment details, or other secrets in job payloads.

## Security boundaries
- Never commit secrets or store OAuth tokens in `store_accounts`.
- Use a managed secret store, TLS, database backups, rate limiting, and audit logging.
- The API does not implement user registration, password storage, or token issuance. A trusted identity provider must issue JWTs.
- The default runtime factory has an empty connector registry; platform OAuth callback routes and credential vault lifecycle are not wired into deployment yet.
- Run migrations as a separate controlled deployment step; the API does not auto-migrate.
- Do not expose publicly until identity-provider integration and security review are complete.

## Railway
Attach a PostgreSQL service, configure the variables above, and set the API start command to the Uvicorn command above. This code change does not create or modify any Railway service.
