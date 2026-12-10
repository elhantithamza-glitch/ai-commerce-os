# PostgreSQL Task Queue

## Implemented

- PostgreSQL-backed durable jobs with JSONB payload/result fields.
- Concurrent atomic claims using `FOR UPDATE SKIP LOCKED`.
- Unique lease tokens fence off stale workers on claim, completion, failure, and renewal.
- Expired leases are reclaimed; jobs at their retry limit become terminal failures.
- Bounded attempts (1–20), delayed execution, bounded error text, and owner-scoped queued cancellation.
- Lease renewal is supported for long-running workers.

## Migration

Apply `migrations/002_task_queue.sql` after `001_initial.sql`. The queue is not wired into the API runtime or a worker process yet.

## Safety / remaining production work

Queue payloads must not contain OAuth credentials, payment secrets, or other secrets. The queue does not execute commerce actions; workers must route work through the allow-listed agent tools and require explicit approval records for side effects.

Before production: add integration tests against a real PostgreSQL instance, worker heartbeat/signal handling, structured audit events, metrics, per-user quotas, dead-letter inspection, retention/cleanup, and operational alerting. SQLite remains available for local tests and lightweight development.
