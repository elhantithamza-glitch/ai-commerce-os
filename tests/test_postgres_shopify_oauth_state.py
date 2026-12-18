from app.services.postgres_shopify_oauth_state import ShopifyOAuthStateStore


class FakeCursor:
    def __init__(self, row=None):
        self.row = row
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, query, params):
        self.calls.append((query, params))

    def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def cursor(self):
        return self._cursor


def test_oauth_state_store_persists_only_digest_and_requires_pending_binding():
    state = "a" * 48
    cursor = FakeCursor(("digest",))
    store = ShopifyOAuthStateStore(lambda: FakeConnection(cursor), ttl_seconds=300)
    store.create(
        owner_id="tenant-a", account_id="account-a",
        shop_domain="shop-a.myshopify.com", state=state,
    )
    query, params = cursor.calls[0]
    assert "verification_status = 'pending'" in query
    assert params[0] != state
    assert len(params[0]) == 64
    assert params[1:] == (
        300, "tenant-a", "account-a", "shop-a.myshopify.com"
    )


def test_oauth_state_store_consumes_state_once_with_exact_tenant_binding():
    state = "b" * 48
    cursor = FakeCursor(("digest",))
    store = ShopifyOAuthStateStore(lambda: FakeConnection(cursor))
    assert store.consume(
        owner_id="tenant-a", account_id="account-a",
        shop_domain="shop-a.myshopify.com", state=state,
    ) is True
    query, params = cursor.calls[0]
    assert "consumed_at IS NULL" in query
    assert "expires_at > NOW()" in query
    assert params[1:] == (
        "tenant-a", "account-a", "shop-a.myshopify.com"
    )


def test_oauth_state_store_returns_false_for_expired_replayed_or_wrong_tenant_state():
    cursor = FakeCursor(None)
    store = ShopifyOAuthStateStore(lambda: FakeConnection(cursor))
    assert store.consume(
        owner_id="tenant-b", account_id="account-a",
        shop_domain="shop-a.myshopify.com", state="c" * 48,
    ) is False


def test_oauth_state_store_validates_ttl_and_state_entropy():
    import pytest

    with pytest.raises(ValueError, match="TTL"):
        ShopifyOAuthStateStore(lambda: FakeConnection(FakeCursor()), ttl_seconds=30)
    store = ShopifyOAuthStateStore(lambda: FakeConnection(FakeCursor()))
    with pytest.raises(ValueError, match="high-entropy"):
        store.consume(
            owner_id="tenant-a", account_id="account-a",
            shop_domain="shop-a.myshopify.com", state="short",
        )


def test_oauth_state_store_requires_pending_binding():
    import pytest

    cursor = FakeCursor(None)
    store = ShopifyOAuthStateStore(lambda: FakeConnection(cursor))
    with pytest.raises(LookupError, match="Pending Shopify binding"):
        store.create(
            owner_id="tenant-a", account_id="account-a",
            shop_domain="shop-a.myshopify.com", state="d" * 48,
        )
