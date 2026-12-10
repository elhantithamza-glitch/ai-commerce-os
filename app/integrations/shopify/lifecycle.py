"""Orchestration for Shopify OAuth callbacks and encrypted token rotation."""
from __future__ import annotations

from typing import Any

from app.integrations.shopify.oauth import (
    ShopifyOAuthError,
    ShopifyTokenClient,
    verify_oauth_callback,
)
from app.integrations.shopify.token_store import EncryptedShopifyTokenStore

_ALLOWED_SCOPES = frozenset({"read_products", "read_orders"})
_REQUIRED_SCOPES = frozenset({"read_products", "read_orders"})


class ShopifyTokenLifecycle:
    """Persist only least-privilege token pairs; never return credentials."""

    def __init__(self, client: ShopifyTokenClient, store: EncryptedShopifyTokenStore) -> None:
        self.client = client
        self.store = store

    @staticmethod
    def _validate_granted_scopes(token_bundle: dict[str, Any]) -> None:
        granted = set(token_bundle["scope"].replace(",", " ").split())
        if not _REQUIRED_SCOPES.issubset(granted) or not granted.issubset(_ALLOWED_SCOPES):
            raise ShopifyOAuthError("Shopify granted scopes do not match approved read-only permissions")

    @staticmethod
    def _public_status(shop: str, token_bundle: dict[str, Any]) -> dict[str, Any]:
        return {
            "shop": shop,
            "scope": token_bundle["scope"],
            "expires_in": token_bundle["expires_in"],
            "refresh_token_expires_in": token_bundle["refresh_token_expires_in"],
        }

    def complete_callback(
        self, query: dict[str, str], client_secret: str, expected_state: str
    ) -> dict[str, Any]:
        """Verify callback signature/state, exchange code, validate scopes, then store."""
        shop = verify_oauth_callback(query, client_secret, expected_state)
        token_bundle = self.client.exchange_code(shop, query["code"])
        self._validate_granted_scopes(token_bundle)
        self.store.save(shop, token_bundle)
        return self._public_status(shop, token_bundle)

    def install(self, shop: str, authorization_code: str) -> dict[str, Any]:
        """Lower-level exchange helper; callers must separately enforce OAuth state."""
        token_bundle = self.client.exchange_code(shop, authorization_code)
        self._validate_granted_scopes(token_bundle)
        self.store.save(shop, token_bundle)
        return self._public_status(shop, token_bundle)

    def refresh(self, shop: str) -> dict[str, Any]:
        current = self.store.get(shop)
        if current is None:
            raise LookupError("No Shopify token pair is stored for this shop")
        rotated = self.client.refresh(shop, current["refresh_token"])
        self._validate_granted_scopes(rotated)
        self.store.save(shop, rotated)
        return self._public_status(shop, rotated)
