from app.connectors.registry import ConnectorRegistry
from app.connectors.types import ConnectorStatus, StoreRecord
from app.services.sync import SyncService


class FakeConnector:
    platform = "shopify"
    status = ConnectorStatus.READY
    scopes = frozenset()

    def list_products(self, *, limit=50):
        return [StoreRecord("shopify", "product", "p1", {"title": "Test"})]

    def list_orders(self, *, limit=50):
        return [StoreRecord("shopify", "order", "o1", {"total": "10"})]

    def list_sales(self, *, limit=50):
        return [StoreRecord("shopify", "sale", "s1", {"amount": "10"})]


class FakeRepository:
    def __init__(self):
        self.keys = set()

    def upsert_records(self, account_id, records):
        before = len(self.keys)
        for record in records:
            self.keys.add((account_id, record.record_type, record.external_id))
        return len(self.keys) - before


def test_sync_account_fetches_all_read_scopes_and_is_idempotent():
    registry = ConnectorRegistry()
    registry.register(FakeConnector())
    repository = FakeRepository()
    service = SyncService(registry, repository)

    first = service.sync_account("shopify", "account-1")
    second = service.sync_account("shopify", "account-1")

    assert [item.status for item in first] == ["succeeded"] * 3
    assert [item.fetched for item in first] == [1, 1, 1]
    assert [item.stored for item in first] == [1, 1, 1]
    assert [item.stored for item in second] == [0, 0, 0]


def test_sync_rejects_blank_account_id():
    registry = ConnectorRegistry()
    registry.register(FakeConnector())
    service = SyncService(registry, FakeRepository())
    import pytest
    with pytest.raises(ValueError):
        service.sync_account("shopify", " ")


def test_sync_does_not_expose_raw_connector_error():
    class BrokenConnector(FakeConnector):
        def list_orders(self, *, limit=50):
            raise RuntimeError("secret-token=do-not-leak")

    registry = ConnectorRegistry()
    registry.register(BrokenConnector())
    results = SyncService(registry, FakeRepository()).sync_account("shopify", "account-1")
    assert results[1].status == "failed"
    assert results[1].error == "RuntimeError"
    assert "secret" not in str(results[1])


def test_sync_rejects_records_from_wrong_platform_or_scope():
    class MalformedConnector(FakeConnector):
        def list_products(self, *, limit=50):
            return [StoreRecord("etsy", "order", "foreign-1", {"title": "wrong"})]

    registry = ConnectorRegistry()
    registry.register(MalformedConnector())
    results = SyncService(registry, FakeRepository()).sync_account("shopify", "account-1")
    assert results[0].status == "failed"
    assert results[0].error == "ValueError"
