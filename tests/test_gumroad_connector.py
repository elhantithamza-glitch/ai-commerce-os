import pytest

from app.connectors.types import ConnectorStatus, ReadScope
from app.integrations.gumroad import GumroadConfig, GumroadConnector
from app.integrations.gumroad.connector import GumroadAPIError


def config(scopes=frozenset({"view_profile", "view_sales"})):
    return GumroadConfig("gumroad-token", scopes)


def test_gumroad_status_and_scope_mapping():
    connector = GumroadConnector(config())
    assert connector.status is ConnectorStatus.READY
    assert connector.scopes == frozenset({ReadScope.PRODUCTS, ReadScope.ORDERS, ReadScope.SALES})
    assert GumroadConnector(GumroadConfig(None)).status is ConnectorStatus.NOT_CONFIGURED


def test_products_use_bearer_auth_and_map_records():
    seen = {}
    def transport(url, headers, timeout):
        seen.update(url=url, headers=headers, timeout=timeout)
        return {"success": True, "products": [{"id": "p-1", "name": "Planner"}]}
    records = GumroadConnector(config(), transport=transport).list_products(limit=1)
    assert records[0].external_id == "p-1"
    assert records[0].record_type == "product"
    assert seen["url"] == "https://api.gumroad.com/v2/products"
    assert seen["headers"]["Authorization"] == "Bearer gumroad-token"


def test_sales_cursor_pagination_maps_orders_and_sales():
    calls = []
    def transport(url, headers, timeout):
        calls.append(url)
        if len(calls) == 1:
            return {"success": True, "sales": [{"id": "s1"}], "next_page_key": "opaque key"}
        return {"success": True, "sales": [{"id": "s2"}]}
    connector = GumroadConnector(config(), transport=transport)
    sales = connector.list_sales(limit=2)
    assert [item.external_id for item in sales] == ["s1", "s2"]
    assert "page_key=opaque+key" in calls[1]
    calls.clear()
    orders = connector.list_orders(limit=1)
    assert orders[0].record_type == "order"


def test_missing_scopes_block_products_and_sales():
    connector = GumroadConnector(config(frozenset({"view_profile"})),
                                 transport=lambda *args: {"success": True, "products": []})
    assert connector.status is ConnectorStatus.READY
    with pytest.raises(PermissionError, match="sales:read"):
        connector.list_sales()
    no_products = GumroadConnector(config(frozenset({"view_sales"})),
                                   transport=lambda *args: {"success": True, "sales": []})
    with pytest.raises(PermissionError, match="products:read"):
        no_products.list_products()


def test_transient_errors_retry_and_permanent_errors_do_not():
    attempts = []
    def flaky(*args):
        attempts.append(1)
        if len(attempts) == 1:
            raise GumroadAPIError("temporary", retryable=True)
        return {"success": True, "products": [{"id": 1}]}
    connector = GumroadConnector(config(), transport=flaky, retry_base_delay=0)
    assert connector.list_products(limit=1)[0].external_id == "1"
    assert len(attempts) == 2

    denied = []
    def forbidden(*args):
        denied.append(1)
        raise GumroadAPIError("forbidden")
    with pytest.raises(GumroadAPIError):
        GumroadConnector(config(), transport=forbidden).list_products()
    assert len(denied) == 1


def test_repeated_page_key_fails_closed_and_no_write_methods():
    connector = GumroadConnector(
        config(),
        transport=lambda url, *args: {
            "success": True, "sales": [{"id": "s1"}], "next_page_key": "same"
        },
    )
    with pytest.raises(GumroadAPIError, match="repeated"):
        connector.list_sales(limit=3)
    assert not hasattr(connector, "create_product")
    assert not hasattr(connector, "refund_sale")

def test_gumroad_sales_filters_are_forwarded_to_every_page():
    calls = []
    def transport(url, headers, timeout):
        calls.append(url)
        if len(calls) == 1:
            return {"success": True, "sales": [{"id": "s1"}], "next_page_key": "cursor"}
        return {"success": True, "sales": [{"id": "s2"}]}
    records = GumroadConnector(config(), transport=transport).list_sales(
        limit=2, after="2026-01-01", before="2026-12-31", product_id="prod-1"
    )
    assert len(records) == 2
    assert "after=2026-01-01" in calls[0]
    assert "before=2026-12-31" in calls[0]
    assert "product_id=prod-1" in calls[0]
    assert "page_key=cursor" in calls[1]
    assert "after=2026-01-01" in calls[1]


def test_gumroad_connector_can_load_token_from_encrypted_vault(tmp_path):
    from cryptography.fernet import Fernet
    from app.integrations.gumroad.token_store import EncryptedGumroadTokenStore

    store = EncryptedGumroadTokenStore(
        tmp_path / "tokens.sqlite3", Fernet.generate_key().decode()
    )
    store.save("seller-1", "vault-token")
    vault_config = GumroadConfig.from_encrypted_store(
        store, "seller-1", frozenset({"view_profile", "view_sales"})
    )
    connector = GumroadConnector(vault_config, transport=lambda *args: {
        "success": True, "products": [{"id": "p1"}]
    })
    assert connector.status is ConnectorStatus.READY
    assert connector.config.access_token == "vault-token"


def test_gumroad_rejects_unsuccessful_http_200_payload():
    connector = GumroadConnector(
        config(), transport=lambda *args: {"success": False, "products": []}
    )
    with pytest.raises(GumroadAPIError, match="rejected"):
        connector.list_products()
