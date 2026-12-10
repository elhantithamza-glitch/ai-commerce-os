"""Small orchestration layer for storing Shopify OAuth token pairs."""
from __future__ import annotations

from typing import Any

from app.integrations.shopify.oauth import ShopifyTokenClient
from app.integrations.shopify.token_store import EncryptedShopifyTokenStore


class ShopifyTokenLifecycle:
    """Persist token pairs after exchange and rotation; never expose them in logs."""

    def __init__(self, client: ShopifyTokenClient, store: EncryptedShopifyTokenStore) -> None:
        self.client = client
        self.store = store

    def install(self, shop: str, authorization_code: str) -> dict[str, Any]:
        token_bundle = self.client.exchange_code(shop, authorization_code)
        self.store.save(shop, token_bundle)
        return {
            "shop": shop,
            "scope": token_bundle["scope"],
            "expires_in": token_bundle["expires_in"],
            "refresh_token_expires_in": token_bundle["refresh_token_expires_in"],
        }

    def refresh(self, shop: str) -> dict[str, Any]:
        current = self.store.get(shop)
        if current is None:
            raise LookupError("No Shopify token pair is stored for this shop")
        rotated = self.client.refresh(shop, current["refresh_token"])
        self.store.save(shop, rotated)
        return {
            "shop": shop,
            "scope": rotated["scope"],
            "expires_in": rotated["expires_in"],
            "refresh_token_expires_in": rotated["refresh_token_expires_in"],
        }
