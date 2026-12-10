import pytest

from app.connectors.types import ConnectorStatus, ReadScope
from app.integrations.ebay.config import EbayConfig
from app.integrations.ebay.connector import EbayAPIError, EbayConnector


INV = "https://api.ebay.com/oauth/api_scope/sell.inventory.readonly"
ORD = "https://api.ebay.com/oauth/api_scope/sell.fulfillment.readonly"


def config(scopes=(INV, ORD), environment="sandbox"):
    return EbayConfig(environment, "id", "secret", "Runame", tuple(scopes))


def test_ebay_connector_maps_inventory_and_orders_read_only():
    calls = []
    def transport(url, headers, timeout):
        calls.append((url, headers))
        if "/inventory_item" in url:
            return {"inventoryItems": [{"sku": "SKU-1", "product": {"title": "Planner"}}]}
        return {"orders": [{"orderId": "ORDER-1", "pricingSummary": {"total": {"value": "12.00"}}}]}
    connector = EbayConnector(config(), "user-token", transport=transport)
    assert connector.status is ConnectorStatus.READY
    products = connector.list_products(limit=1)
    orders = connector.list_orders(limit=1)
    sales = connector.list_sales(limit=1)
    assert products[0].external_id == "SKU-1"
    assert orders[0].external_id == "ORDER-1"
    assert sales[0].record_type == "sale"
    assert calls[0][1]["Authorization"] == "Bearer user-token"
    assert calls[0][1]["X-EBAY-C-MARKETPLACE-ID"] == "EBAY_US"


def test_ebay_connector_enforces_scopes_and_no_write_methods():
    inventory_only = EbayConnector(config((INV,)), "token",
        transport=lambda *args: {"inventoryItems": []})
    assert inventory_only.status is ConnectorStatus.READY
    with pytest.raises(PermissionError, match="orders:read"):
        inventory_only.list_orders()
    orders_only = EbayConnector(config((ORD,)), "token",
        transport=lambda *args: {"orders": []})
    with pytest.raises(PermissionError, match="products:read"):
        orders_only.list_products()
    assert not hasattr(orders_only, "create_listing")
    assert not hasattr(orders_only, "refund_order")


def test_ebay_connector_paginates_orders_and_fails_closed_on_bad_payload():
    calls = []
    def transport(url, headers, timeout):
        calls.append(url)
        if "offset=0" in url:
            return {"orders": [{"orderId": "1"}]}
        return {"orders": [{"orderId": "2"}]}
    connector = EbayConnector(config((ORD,)), "token", transport=transport, page_size=1)
    assert [x.external_id for x in connector.list_orders(limit=2)] == ["1", "2"]
    assert "offset=1" in calls[1]
    bad = EbayConnector(config((ORD,)), "token", transport=lambda *args: {})
    with pytest.raises(EbayAPIError, match="missing orders"):
        bad.list_orders()


def test_ebay_connector_retries_transient_errors_only():
    calls = []
    def flaky(*args):
        calls.append(1)
        if len(calls) == 1:
            raise EbayAPIError("temporary", retryable=True)
        return {"inventoryItems": []}
    connector = EbayConnector(config((INV,)), "token", transport=flaky, retry_base_delay=0)
    assert connector.list_products() == []
    assert len(calls) == 2
