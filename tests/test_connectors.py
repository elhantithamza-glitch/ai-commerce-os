from dataclasses import dataclass

import pytest

from app.connectors import ConnectorRegistry, ConnectorStatus, ReadScope, StoreRecord
from app.connectors.types import validate_limit


@dataclass
class FakeConnector:
    platform: str = "shopify"
    status: ConnectorStatus = ConnectorStatus.READY
    scopes: frozenset[ReadScope] = frozenset({ReadScope.PRODUCTS, ReadScope.ORDERS})

    def list_products(self, *, limit: int = 50) -> list[StoreRecord]:
        validate_limit(limit)
        return [StoreRecord(self.platform, "product", "p-1", {"title": "Sample"})]

    def list_orders(self, *, limit: int = 50) -> list[StoreRecord]:
        validate_limit(limit)
        return []

    def list_sales(self, *, limit: int = 50) -> list[StoreRecord]:
        validate_limit(limit)
        return []


def test_registry_returns_only_ready_registered_connectors():
    registry = ConnectorRegistry()
    adapter = FakeConnector()
    registry.register(adapter)
    assert registry.get("SHOPIFY") is adapter
    assert registry.statuses() == {"shopify": ConnectorStatus.READY}


def test_registry_rejects_duplicates_and_unknown_platforms():
    registry = ConnectorRegistry()
    registry.register(FakeConnector())
    with pytest.raises(ValueError):
        registry.register(FakeConnector())
    with pytest.raises(LookupError):
        registry.get("etsy")


def test_registry_blocks_not_ready_connectors():
    registry = ConnectorRegistry()
    registry.register(FakeConnector(status=ConnectorStatus.NOT_CONFIGURED))
    with pytest.raises(RuntimeError):
        registry.get("shopify")


def test_read_limit_is_bounded_and_typed():
    for invalid in (0, 101):
        with pytest.raises(ValueError):
            validate_limit(invalid)
    with pytest.raises(TypeError):
        validate_limit(True)
