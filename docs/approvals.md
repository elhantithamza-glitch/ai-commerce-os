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
- `GET /v1/approval-events?limit=100`: owner-scoped audit history (maximum 200 entries). Events record proposal, approval/rejection, and executor consumption.

All endpoints require a verified HS256 JWT. Owner identity comes only from the token subject. The API does not execute an approved action.

## Execution safety and limitations
The repository exposes an atomic single-use `consume` operation for a future executor. The current worker still rejects side-effecting handlers and does not consume approvals or execute store mutations. This is intentional: approval persistence alone is not sufficient to authorize execution until an executor can atomically validate and consume the exact action immediately before the side effect.

Apply `migrations/004_approval_events.sql` after migrations 001–003. Proposal, approval/rejection, and executor-consumption events are inserted in the same database transaction as the corresponding state change. The API exposes only the authenticated owner's event history. The table is append-only by application convention; database-level privilege enforcement and external tamper-evident log shipping are not yet configured. Migrations are not run automatically.
