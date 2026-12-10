# Task Queue — Phase 2

## SQLite development queue

- Durable local job records with user ID, task type, JSON payload, status, attempts, timestamps, and errors.
- Atomic worker claims using SQLite write transactions.
- Lease tokens fence off stale workers after a lease expires and a job is reclaimed.
- Bounded retry attempts, configurable retry delays, delayed jobs, and owner-scoped queued cancellation.

## PostgreSQL multi-worker queue (prototype)

- PostgreSQL adapter in `app/queue/postgres.py`, using `FOR UPDATE SKIP LOCKED` for concurrent workers.
- Expired leases can be reclaimed; exhausted jobs are marked failed.
- Lease renewal, bounded retry handling, and active-lease checks on completion/failure are implemented.
- Apply `migrations/002_task_queue.sql` after `001_initial.sql`.
- Focused unit tests cover claim query shape and input guards.

## Safety and operational boundaries

The queue does not itself execute commerce actions. Workers must still use the allow-listed tool registry and explicit approval records for side-effecting operations. Queue payloads must not contain credentials or payment secrets.

## Remaining production work

The PostgreSQL adapter is not wired into the runtime or a worker process. Real-PostgreSQL integration tests, worker heartbeat/shutdown handling, structured audit events, metrics, per-user quotas, dead-letter inspection, retention/cleanup, and alerting remain outstanding. No Railway or n8n worker is deployed.
