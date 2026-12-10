# Approval events and audit history

The API exposes `GET /v1/approval-events?limit=100` for owner-scoped audit history (maximum 200 entries). Events record proposal, approval/rejection, and executor consumption.

The approval-events migration is `migrations/004_approval_events.sql` and must be applied after migrations 001–003. Proposal, approval/rejection, and executor-consumption events are inserted in the same database transaction as the corresponding state change. The API exposes only the authenticated owner's event history.

The table is append-only by application convention; database-level privilege enforcement and external tamper-evident log shipping are not yet configured. Migrations are not run automatically.
