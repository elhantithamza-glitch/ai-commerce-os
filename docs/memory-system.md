# Memory System — Phase 1

## Scope

The first memory layer is a durable SQLite key/value store. Records are scoped by
(user_id, namespace, key), serialized as JSON, and can have an optional expiry.
The API supports set/upsert, get, list, and delete. SQLite WAL mode and a composite
primary key support safe local persistence and user separation.

## Safety boundaries

- Memory is written only when an application caller explicitly invokes set().
- No conversation scraping, automatic extraction, or credential collection is implemented.
- Every read, update, and delete is scoped to the supplied user_id.
- Callers should not store passwords, API keys, payment credentials, or other secrets.
- Use TTL for short-lived operational context; use namespaces to separate project areas.
- This is a local persistence primitive, not yet a semantic/vector search system.

## Integration plan

1. Add a repository interface and PostgreSQL adapter when the production database settings are confirmed.
2. Add audited memory access to task runtime, with explicit allow-listed memory tools.
3. Add retention policies and user-facing inspect/delete controls.
4. Add semantic retrieval only after evaluating data isolation and retention requirements.

## Current limitations

SQLite is suitable for development and a single-node prototype. It is not a replacement
for the existing production Postgres architecture. Encryption-at-rest, multi-process
migration management, audit events, and UI controls remain future work.
