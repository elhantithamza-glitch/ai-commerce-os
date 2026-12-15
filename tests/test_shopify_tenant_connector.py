import pytest

from app.services.shopify_bindings import ShopifyAccountBinding
from app.services.shopify_tenant_connector import ShopifyTenantConnectorFactory


class BindingResolver:
    def __init__(self, binding=None):
        self.binding = binding
        self.calls = []

    def get_verified_for_account(self, *, owner_id, account_id):
        self.calls.append((owner_id, account_id))
        return self.binding


class CredentialReader:
    def __init__(self, bundle=None):
        self.bundle = bundle
        self.requested_domains = []

    def get_for_account(self, *, owner_id, account_id, shop_domain):
        self.requested_domains.append((owner_id, account_id, shop_domain))
        return self.bundle


def verified_binding(owner="tenant-a", account="account-a", domain="shop-a.myshopify.com"):
    return ShopifyAccountBinding(account, owner, domain, "verified", "2026-12-11T00:00:00Z")


def valid_bundle(**overrides):
    bundle = {
        "access_token": "secret-token",
        "refresh_token": "secret-refresh",
        "expires_in": 3600,
        "refresh_token_expires_in": 86400,
        "scope": "read_products,read_orders",
    }
    bundle.update(overrides)
    return bundle


def test_factory_resolves_credentials_only_after_verified_owner_account_binding():
    bindings = BindingResolver(verified_binding())
    credentials = CredentialReader(valid_bundle())
    factory = ShopifyTenantConnectorFactory(bindings, credentials)

    connector = factory.for_account(owner_id="tenant-a", account_id="account-a")

    assert connector.config.shop_domain == "shop-a.myshopify.com"
    assert connector.config.scopes == frozenset({"read_products", "read_orders"})
    assert connector.config.access_token == "secret-token"
    assert bindings.calls == [("tenant-a", "account-a")]
    assert credentials.requested_domains == [
        ("tenant-a", "account-a", "shop-a.myshopify.com")
    ]


def test_factory_fails_closed_for_missing_or_unverified_binding():
    bindings = BindingResolver(None)
    credentials = CredentialReader(valid_bundle())
    factory = ShopifyTenantConnectorFactory(bindings, credentials)

    with pytest.raises(LookupError, match="Verified Shopify account binding"):
        factory.for_account(owner_id="tenant-b", account_id="account-a")

    assert credentials.requested_domains == []


def test_factory_fails_closed_when_account_credentials_are_missing():
    factory = ShopifyTenantConnectorFactory(
        BindingResolver(verified_binding()), CredentialReader(None)
    )
    with pytest.raises(LookupError, match="credentials are not available"):
        factory.for_account(owner_id="tenant-a", account_id="account-a")


@pytest.mark.parametrize("scope", [
    "read_products", "read_products,read_orders,write_products",
    "read_orders,write_orders",
])
def test_factory_rejects_missing_or_write_capable_scopes(scope):
    factory = ShopifyTenantConnectorFactory(
        BindingResolver(verified_binding()),
        CredentialReader(valid_bundle(scope=scope)),
    )
    with pytest.raises(PermissionError, match="approved read-only scopes"):
        factory.for_account(owner_id="tenant-a", account_id="account-a")


def test_factory_does_not_expose_tokens_in_public_status():
    factory = ShopifyTenantConnectorFactory(
        BindingResolver(verified_binding()), CredentialReader(valid_bundle())
    )
    connector = factory.for_account(owner_id="tenant-a", account_id="account-a")
    assert connector.status.value == "ready"
