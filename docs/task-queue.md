# Task Queue — Phase 2

## Implemented

- Durable SQLite job records with user ID, task type, JSON payload, status, attempts, timestamps and errors.
- Atomic worker claims using SQLite write transactions.
- Lease tokens fence off stale workers after a lease expires and a job is reclaimed.
- Bounded retry attempts and configurable retry delays.
- Delayed jobs and owner-scoped cancellation of queued jobs.
- Terminal success, failure, and cancelled states.

## Safety and operational boundaries

The queue does not itself execute commerce actions. It stores and leases work for a worker;
workers must still use the allow-listed tool registry and explicit approval records for
side-effecting operations. Queue payloads must not contain credentials or payment secrets.

## Limitations / next integration

This is a SQLite prototype, not a distributed production queue. Before multi-worker
production use, move persistence to PostgreSQL with transactional row locking, add
heartbeat/lease renewal, structured audit events, metrics, per-user quotas, and dead-letter
inspection. A worker process and scheduler are not yet connected to Railway or n8n.
