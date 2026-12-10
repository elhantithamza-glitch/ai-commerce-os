# Durable action approvals

## Purpose
Approval records are persisted in PostgreSQL and are scoped to the authenticated owner. Every proposal binds an action type to a canonical SHA-256 digest of its JSON payload. A changed payload, action type, owner, expired proposal, rejected proposal, or already-consumed approval cannot pass the consume operation.

## Lifecycle
- `proposed`: created with a bounded expiry (one hour by default).
- `approved` / `rejected`: the owner makes one decision while the proposal is pending and unexpired.
- `consumed`: an approved record is atomically consumed once for the exact owner, action type, and payload digest.
- `expired`: reserved as a terminal state for expiry processing; no background expiry sweeper is wired yet. Expired proposals cannot be decided or consumed even while their stored status remains proposed/approved.

## API
- `POST /v1/approvals`: create a proposal (`action_type`, `payload`).
- `GET /v1/approvals`: list the authenticated owner's records.
- `GET /v1/approvals/{action_id}`: fetch one owner's record; foreign records return 404.
- `POST /v1/approvals/{action_id}/decision`: body `{"approve": true}` or `false`.

All endpoints require a verified HS256 JWT. Owner identity comes only from the token subject. The API does not execute an approved action.

## Execution safety and limitations
The worker registry now has an explicit `register_approved` path. It requires a durable approval repository, consumes a matching approval for the job owner/action/payload before invoking the side-effect callback, and refuses execution if the approval is missing or mismatched. Consumption happens before the external effect, so this is at-most-once authorization: a crash after consumption may require a fresh approval. It is not a distributed transaction with the external platform. The production worker process still registers only the read-only `research.prepare` handler; no store mutation handlers are enabled.

Apply `migrations/003_action_approvals.sql` after migrations 001 and 002. The migration is not run automatically. Repository and worker tests use fake connections/repositories. A real PostgreSQL integration test and live deployment are not yet available.
