import hashlib
import hmac

import pytest

from app.integrations.shopify.oauth import ShopifyOAuthError
from app.services.shopify_oauth_callback import ShopifyOAuthCallbackService


def signed_query(secret="app-secret", state="s" * 48, **overrides):
    query = {
        "code": "authorization-code",
        "shop": "shop-a.myshopify.com",
        "state": state,
        "timestamp": "1765836000",
    }
    query.update(overrides)
    message = "&".join(
        f"{key}={value}" for key, value in sorted(query.items())
    )
    query["hmac"] = hmac.new(
        secret.encode(), message.encode(), hashlib.sha256
    ).hexdigest()
    return query


class StateStore:
    def __init__(self, valid=True):
        self.valid = valid
        self.calls = []

    def consume(self, **kwargs):
        self.calls.append(kwargs)
        return self.valid


class TokenClient:
    def __init__(self, bundle=None):
        self.bundle = bundle or {
            "access_token": "access-secret",
            "expires_in": 3600,
            "refresh_token": "refresh-secret",
            "refresh_token_expires_in": 7776000,
            "scope": "read_products,read_orders",
        }
        self.calls = []

    def exchange_code(self, shop, code):
        self.calls.append((shop, code))
        return self.bundle


class CredentialStore:
    def __init__(self):
        self.saved = []
        self.deleted = []

    def save_for_account(self, **kwargs):
        self.saved.append(kwargs)

    def delete_for_account(self, **kwargs):
        self.deleted.append(kwargs)
        return True


class BindingService:
    def __init__(self, fail=False):
        self.fail = fail
        self.calls = []

    def mark_verified(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise RuntimeError("binding verification failed")
        return type("Binding", (), {"verification_status": "verified"})()


def make_service(*, state_valid=True, bundle=None, binding_fail=False):
    state = StateStore(state_valid)
    tokens = TokenClient(bundle)
    credentials = CredentialStore()
    bindings = BindingService(binding_fail)
    service = ShopifyOAuthCallbackService(
        client_secret="app-secret",
        token_client=tokens,
        state_store=state,
        credential_store=credentials,
        binding_service=bindings,
    )
    return service, state, tokens, credentials, bindings


def test_callback_completes_hmac_state_token_exchange_and_binding():
    service, state, tokens, credentials, bindings = make_service()
    result = service.complete(
        owner_id="tenant-a", account_id="account-a", query=signed_query()
    )
    assert result.verification_status == "verified"
    assert result.granted_scopes == frozenset({"read_products", "read_orders"})
    assert state.calls[0]["owner_id"] == "tenant-a"
    assert tokens.calls == [("shop-a.myshopify.com", "authorization-code")]
    assert credentials.saved[0]["oauth_state"] == "s" * 48
    assert bindings.calls[0]["account_id"] == "account-a"


def test_callback_rejects_bad_hmac_before_consuming_state():
    service, state, tokens, credentials, bindings = make_service()
    query = signed_query()
    query["hmac"] = "0" * 64
    with pytest.raises(ShopifyOAuthError, match="signature"):
        service.complete(owner_id="tenant-a", account_id="account-a", query=query)
    assert state.calls == []
    assert tokens.calls == []
    assert credentials.saved == []


def test_callback_rejects_invalid_or_replayed_state_before_token_exchange():
    service, state, tokens, credentials, bindings = make_service(state_valid=False)
    with pytest.raises(ShopifyOAuthError, match="state"):
        service.complete(
            owner_id="tenant-a", account_id="account-a", query=signed_query()
        )
    assert len(state.calls) == 1
    assert tokens.calls == []
    assert credentials.saved == []


@pytest.mark.parametrize("scope", [
    "read_products", "read_products read_orders write_products", "write_orders",
])
def test_callback_rejects_missing_or_write_capable_scopes(scope):
    service, state, tokens, credentials, bindings = make_service(
        bundle={
            "access_token": "access-secret",
            "expires_in": 3600,
            "refresh_token": "refresh-secret",
            "refresh_token_expires_in": 7776000,
            "scope": scope,
        }
    )
    with pytest.raises(ShopifyOAuthError, match="scopes are not approved"):
        service.complete(
            owner_id="tenant-a", account_id="account-a", query=signed_query()
        )
    assert credentials.saved == []
    assert bindings.calls == []


def test_callback_removes_credentials_if_binding_verification_fails():
    service, state, tokens, credentials, bindings = make_service(binding_fail=True)
    with pytest.raises(RuntimeError, match="binding verification failed"):
        service.complete(
            owner_id="tenant-a", account_id="account-a", query=signed_query()
        )
    assert len(credentials.saved) == 1
    assert credentials.deleted == [{"owner_id": "tenant-a", "account_id": "account-a"}]


def test_callback_requires_owner_and_account_identity():
    service, *_ = make_service()
    with pytest.raises(ValueError, match="owner and account"):
        service.complete(owner_id="", account_id="account-a", query=signed_query())
