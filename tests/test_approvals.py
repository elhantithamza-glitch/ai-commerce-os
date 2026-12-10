from datetime import timedelta

import pytest

from app.approvals.postgres import PostgresApprovalRepository, payload_digest


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.row = None
        self.rows = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, query, params=()):
        self.connection.calls.append((query, params))
        if "INSERT INTO action_approvals" in query:
            self.row = {
                "action_id": params[0], "owner_id": params[1],
                "action_type": params[2], "payload_sha256": params[4],
                "status": "proposed",
            }
        elif "SET status = %s" in query:
            self.row = (
                {"action_id": params[2], "action_type": "store.publish",
                 "payload_sha256": "a" * 64}
                if self.connection.decide_ok else None
            )
        elif "SET status = 'consumed'" in query:
            self.row = (
                {"action_id": params[0], "owner_id": params[1],
                 "action_type": params[2], "payload_sha256": params[3],
                 "status": "consumed"}
                if self.connection.consume_ok else None
            )
        elif "SELECT * FROM action_approvals WHERE owner_id" in query:
            self.row = self.connection.selected
        elif "SELECT * FROM action_approvals" in query:
            self.rows = self.connection.listed

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows


class FakeConnection:
    def __init__(self):
        self.calls = []
        self.decide_ok = True
        self.consume_ok = True
        self.selected = None
        self.listed = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def cursor(self, row_factory=None):
        return FakeCursor(self)


def test_payload_digest_is_order_independent_and_changes_with_payload():
    assert payload_digest({"a": 1, "b": 2}) == payload_digest({"b": 2, "a": 1})
    assert payload_digest({"a": 1}) != payload_digest({"a": 2})


def test_payload_digest_rejects_non_json_and_nan():
    with pytest.raises(ValueError):
        payload_digest({"bad": object()})
    with pytest.raises(ValueError):
        payload_digest({"bad": float("nan")})


def test_propose_persists_owner_type_payload_hash_and_expiry():
    conn = FakeConnection()
    repo = PostgresApprovalRepository(lambda: conn)
    record = repo.propose("owner-1", "store.publish", {"listing_id": "L1"})
    assert record["status"] == "proposed"
    query, params = next(call for call in conn.calls if "INSERT INTO action_approvals" in call[0])
    assert "INSERT INTO action_approvals" in query
    assert params[1:3] == ("owner-1", "store.publish")
    assert params[4] == payload_digest({"listing_id": "L1"})


def test_decide_is_owner_scoped_and_only_pending():
    conn = FakeConnection()
    repo = PostgresApprovalRepository(lambda: conn)
    assert repo.decide("owner-1", "action-1", approve=True)
    query, params = next(call for call in conn.calls if "UPDATE action_approvals" in call[0])
    assert "owner_id = %s" in query and "status = 'proposed'" in query
    assert params == ("approved", "owner-1", "action-1", "owner-1")
    conn.decide_ok = False
    assert not repo.decide("owner-2", "action-1", approve=True)


def test_consume_binds_owner_type_and_exact_payload_and_is_single_use():
    conn = FakeConnection()
    repo = PostgresApprovalRepository(lambda: conn)
    consumed = repo.consume("owner-1", "action-1", "store.publish", {"listing_id": "L1"})
    assert consumed["status"] == "consumed"
    query, params = next(call for call in conn.calls if "SET status = 'consumed'" in call[0])
    assert "status = 'approved'" in query and "expires_at > NOW()" in query
    assert params == (
        "action-1", "owner-1", "store.publish",
        payload_digest({"listing_id": "L1"}),
    )
    conn.consume_ok = False
    assert repo.consume("owner-1", "action-1", "store.publish", {"listing_id": "L1"}) is None


def test_invalid_ttl_and_list_limit_are_rejected():
    repo = PostgresApprovalRepository(lambda: FakeConnection())
    with pytest.raises(ValueError):
        repo.propose("owner", "action", {}, ttl=timedelta(0))
    with pytest.raises(ValueError):
        repo.list_for_owner("owner", limit=101)
