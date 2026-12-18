"""Resolve read-only Shopify connectors from verified tenant/account bindings."""
from __future__ import annotations

from typing import Protocol

from app.integrations.shopify.config import ShopifyConfig
from app.integrations.shopify.connector import ShopifyConnector

_ALLOWED_SCOPES = frozenset({"read_products", "read_orders"})
_REQUIRED_SCOPES = frozenset({"read_products", "read_orders"})


class ShopifyBindingResolver(Protocol):
    def get_verified_for_account(
        self, *, owner_id: str, account_id: str
    ): ...


class ShopifyCredentialReader(Protocol):
    def get_for_account(
        self, *, owner_id: str, account_id: str, shop_domain: str
    ) -> dict | None: ...


class ShopifyTenantConnectorFactory:
    """Build a connector only after owner/account binding and credentials resolve.

    This is an internal read-only service primitive, not an HTTP endpoint. The
    local SQLite token vault remains a prototype and must not be used as a
    horizontally scaled production credential service.
    """

    def __init__(
        self,
        bindings: ShopifyBindingResolver,
        credentials: ShopifyCredentialReader,
        *,
        api_version: str = "2026-10",
    ) -> None:
        if not api_version.strip():
            raise ValueError("Shopify API version is required")
        self._bindings = bindings
        self._credentials = credentials
        self._api_version = api_version

    def for_account(self, *, owner_id: str, account_id: str) -> ShopifyConnector:
        binding = self._bindings.get_verified_for_account(
            owner_id=owner_id, account_id=account_id
        )
        if binding is None:
            raise LookupError("Verified Shopify account binding not found")

        bundle = self._credentials.get_for_account(
            owner_id=owner_id,
            account_id=account_id,
            shop_domain=binding.shop_domain,
        )
        if bundle is None:
            raise LookupError("Shopify credentials are not available for this account")

        granted = set(str(bundle.get("scope", "")).replace(",", " ").split())
        if not _REQUIRED_SCOPES.issubset(granted) or not granted.issubset(_ALLOWED_SCOPES):
            raise PermissionError("Shopify credentials do not have approved read-only scopes")
        access_token = bundle.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise PermissionError("Shopify credentials are invalid")

        config = ShopifyConfig(
            shop_domain=binding.shop_domain,
            access_token=access_token,
            api_version=self._api_version,
            scopes=frozenset(granted),
        )
        return ShopifyConnector(config)
