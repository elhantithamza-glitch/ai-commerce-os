"""Tenant-scoped Shopify shop binding metadata; never stores OAuth credentials."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

_SHOP_DOMAIN = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.myshopify\.com$")


@dataclass(frozen=True, slots=True)
class ShopifyAccountBinding:
    account_id: str
    owner_id: str
    shop_domain: str
    verification_status: str
    verified_at: object | None = None


class ShopifyAccountBindingRepository(Protocol):
    def create_pending(
        self, *, owner_id: str, account_id: str, shop_domain: str
    ) -> ShopifyAccountBinding: ...

    def mark_verified(
        self, *, owner_id: str, account_id: str, shop_domain: str
    ) -> ShopifyAccountBinding: ...

    def get_verified_for_account(
        self, *, owner_id: str, account_id: str
    ) -> ShopifyAccountBinding | None: ...


class ShopifyAccountBindingService:
    """Create pending bindings and resolve only verified owner/account pairs.

    mark_verified is a post-OAuth-callback persistence step. Its caller MUST
    first validate one-time server-side OAuth state, callback HMAC, shop domain,
    granted scopes, and durable credential storage. It is not an ownership
    verification endpoint and must never be exposed directly to clients.
    """

    def __init__(self, repository: ShopifyAccountBindingRepository) -> None:
        self.repository = repository

    @staticmethod
    def _identity(owner_id: str, account_id: str) -> None:
        if not owner_id.strip() or not account_id.strip():
            raise ValueError("owner and account IDs are required")

    @staticmethod
    def _domain(shop_domain: str) -> str:
        normalized = shop_domain.strip().lower()
        if not _SHOP_DOMAIN.fullmatch(normalized):
            raise ValueError("invalid Shopify shop domain")
        return normalized

    def register_pending(
        self, *, owner_id: str, account_id: str, shop_domain: str
    ) -> ShopifyAccountBinding:
        self._identity(owner_id, account_id)
        return self.repository.create_pending(
            owner_id=owner_id, account_id=account_id,
            shop_domain=self._domain(shop_domain),
        )

    def mark_verified(
        self, *, owner_id: str, account_id: str, shop_domain: str
    ) -> ShopifyAccountBinding:
        """Mark only the matching pending tenant/account/shop tuple as verified."""
        self._identity(owner_id, account_id)
        return self.repository.mark_verified(
            owner_id=owner_id, account_id=account_id,
            shop_domain=self._domain(shop_domain),
        )

    def get_verified_for_account(
        self, *, owner_id: str, account_id: str
    ) -> ShopifyAccountBinding | None:
        self._identity(owner_id, account_id)
        return self.repository.get_verified_for_account(
            owner_id=owner_id, account_id=account_id
        )
