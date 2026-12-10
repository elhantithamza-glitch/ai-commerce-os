# ruff: noqa: I001

from app.connectors.types import ConnectorStatus
from app.integrations.shopify import ShopifyConfig, ShopifyConnector
from app.integrations.shopify.connector import ShopifyAPIError

import pytest


TOKEN = "test-token-not-a-real-secret"


def config(scopes=frozenset({"read_products", "read_orders"})):
    return ShopifyConfig("demo-store.myshopify.com", TOKEN, "2026-10", scopes)


def test_status_requires_domain_token_and_read_scope():
    assert ShopifyConnector(config()).status is ConnectorStatus.READY
    assert ShopifyConnector(ShopifyConfig(None, None)).status is ConnectorStatus.NOT_CONFIGURED
    assert ShopifyConnector(config(frozenset())).status is ConnectorStatus.NOT_CONFIGURED


def test_products_query_maps_normalized_store_records():
    seen = {}

    def transport(url, token, payload, timeout):
        seen.update(url=url, token=token, payload=payload, timeout=timeout)
        return {"data": {"products": {"edges": [{"node": {"id": "gid://shopify/Product/1", "title": "Mug"}}]}}}

    connector = ShopifyConnector(config(), transport=transport)
    records = connector.list_products(limit=7)
    assert records[0].record_type == "product"
    assert records[0].external_id == "gid://shopify/Product/1"
    assert records[0].data["title"] == "Mug"
    assert seen["url"] == "https://demo-store.myshopify.com/admin/api/2026-10/graphql.json"
    assert seen["token"] == TOKEN
    assert seen["payload"]["variables"] == {"first": 7}


def test_orders_and_sales_are_read_only_and_require_scopes():
    def transport(url, token, payload, timeout):
        return {"data": {"orders": {"edges": [{"node": {
            "id": "gid://shopify/Order/2", "name": "#1002", "createdAt": "2026-12-10",
            "displayFinancialStatus": "PAID", "totalPriceSet": {"shopMoney": {"amount": "25.00", "currencyCode": "USD"}},
        }}]}}}

    connector = ShopifyConnector(config(), transport=transport)
    assert connector.list_orders()[0].record_type == "order"
    sale = connector.list_sales()[0]
    assert sale.record_type == "sale"
    assert sale.data["total"]["shopMoney"]["amount"] == "25.00"
    restricted = ShopifyConnector(config(frozenset({"read_products"})), transport=transport)
    with pytest.raises(PermissionError):
        restricted.list_orders()


def test_invalid_limit_and_graphql_errors_are_rejected():
    connector = ShopifyConnector(config(), transport=lambda *args: {"errors": [{"message": "private data"}]})
    with pytest.raises(ValueError):
        connector.list_products(limit=101)
    with pytest.raises(ShopifyAPIError, match="returned errors"):
        connector.list_products()
