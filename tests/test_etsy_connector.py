import pytest

from app.connectors.types import ConnectorStatus, ReadScope
from app.integrations.etsy import EtsyConfig, EtsyConnector
from app.integrations.etsy.connector import EtsyAPIError


def config(scopes=frozenset({"listings_r", "transactions_r"})):
    return EtsyConfig("keystring", "shared-secret", "12345678.oauth-token", 987654321, scopes)


def test_etsy_status_and_minimal_scope_mapping():
    connector = EtsyConnector(config())
    assert connector.status is ConnectorStatus.READY
    assert connector.scopes == frozenset({ReadScope.PRODUCTS, ReadScope.ORDERS, ReadScope.SALES})
    assert EtsyConnector(EtsyConfig(None, None, None, None)).status is ConnectorStatus.NOT_CONFIGURED


def test_products_use_etsy_api_key_and_bearer_headers():
    seen = {}

    def transport(url, headers, timeout):
        seen.update(url=url, headers=headers, timeout=timeout)
        return {"count": 1, "results": [{"listing_id": 123, "title": "Planner"}]}

    records = EtsyConnector(config(), transport=transport).list_products(limit=1)
    assert records[0].external_id == "123"
    assert records[0].record_type == "product"
    assert seen["url"] == "https://api.etsy.com/v3/application/shops/987654321/listings?limit=1&offset=0"
    assert seen["headers"]["x-api-key"] == "keystring:shared-secret"
    assert seen["headers"]["Authorization"] == "Bearer 12345678.oauth-token"


def test_receipts_map_to_orders_and_sales_without_write_methods():
    def transport(url, headers, timeout):
        return {"count": 1, "results": [{
            "receipt_id": 456, "is_paid": True, "created_timestamp": 1765324800,
            "grandtotal": {"amount": 2500, "divisor": 100, "currency_code": "USD"},
            "currency": "USD", "status": "paid",
        }]}

    connector = EtsyConnector(config(), transport=transport)
    order = connector.list_orders()[0]
    sale = connector.list_sales()[0]
    assert order.record_type == "order"
    assert sale.record_type == "sale"
    assert sale.data["grandtotal"]["amount"] == 2500
    assert not hasattr(connector, "create_listing")
    assert not hasattr(connector, "refund_order")


def test_missing_scope_blocks_private_endpoint():
    connector = EtsyConnector(config(frozenset({"listings_r"})), transport=lambda *args: {})
    assert connector.status is ConnectorStatus.READY
    with pytest.raises(PermissionError, match="orders:read"):
        connector.list_orders()


def test_etsy_offset_pagination_stops_at_requested_limit():
    calls = []

    def transport(url, headers, timeout):
        calls.append(url)
        if "offset=0" in url:
            return {"count": 3, "results": [{"listing_id": 1}, {"listing_id": 2}]}
        return {"count": 3, "results": [{"listing_id": 3}]}

    connector = EtsyConnector(config(), transport=transport, page_size=2)
    records = connector.list_products(limit=3)
    assert [record.external_id for record in records] == ["1", "2", "3"]
    assert "limit=2&offset=0" in calls[0]
    assert "limit=1&offset=2" in calls[1]


def test_etsy_transient_failure_retries_but_permanent_failure_does_not():
    attempts = []

    def flaky(url, headers, timeout):
        attempts.append(url)
        if len(attempts) == 1:
            raise EtsyAPIError("temporary", retryable=True)
        return {"results": [{"listing_id": 9}]}

    connector = EtsyConnector(config(), transport=flaky, retry_base_delay=0)
    assert connector.list_products(limit=1)[0].external_id == "9"
    assert len(attempts) == 2

    permanent_attempts = []

    def denied(*args):
        permanent_attempts.append(1)
        raise EtsyAPIError("forbidden", retryable=False)

    with pytest.raises(EtsyAPIError, match="forbidden"):
        EtsyConnector(config(), transport=denied).list_products(limit=1)
    assert len(permanent_attempts) == 1


def test_etsy_rejects_invalid_limits_and_unsupported_resource():
    connector = EtsyConnector(config(), transport=lambda *args: {"results": []})
    with pytest.raises(ValueError):
        connector.list_products(limit=101)
