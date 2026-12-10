from app.connectors.bootstrap import build_connector_registry
from app.connectors.types import ConnectorStatus, ReadScope


def test_runtime_registry_exposes_shopify_as_not_configured_without_credentials(monkeypatch):
    for name in (
        "SHOPIFY_SHOP_DOMAIN",
        "SHOPIFY_ACCESS_TOKEN",
        "SHOPIFY_SCOPES",
        "SHOPIFY_API_VERSION",
    ):
        monkeypatch.delenv(name, raising=False)

    registry = build_connector_registry()

    assert registry.statuses() == {"shopify": ConnectorStatus.NOT_CONFIGURED}


def test_runtime_registry_marks_shopify_ready_only_with_domain_token_and_read_scopes(monkeypatch):
    monkeypatch.setenv("SHOPIFY_SHOP_DOMAIN", "demo-store.myshopify.com")
    monkeypatch.setenv("SHOPIFY_ACCESS_TOKEN", "test-token-not-a-real-secret")
    monkeypatch.setenv("SHOPIFY_SCOPES", "read_products read_orders")

    registry = build_connector_registry()

    assert registry.statuses() == {"shopify": ConnectorStatus.READY}
    assert registry.get("shopify").scopes == {ReadScope.PRODUCTS, ReadScope.ORDERS, ReadScope.SALES}
    assert registry.get("shopify").platform == "shopify"


def test_runtime_registry_reports_only_the_granted_read_scopes(monkeypatch):
    monkeypatch.setenv("SHOPIFY_SHOP_DOMAIN", "demo-store.myshopify.com")
    monkeypatch.setenv("SHOPIFY_ACCESS_TOKEN", "test-token-not-a-real-secret")
    monkeypatch.setenv("SHOPIFY_SCOPES", "read_products")

    registry = build_connector_registry()

    assert registry.statuses() == {"shopify": ConnectorStatus.READY}
    assert registry.get("shopify").scopes == {ReadScope.PRODUCTS}
