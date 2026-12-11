"""Tenant-scoped Shopify shop binding metadata; never stores OAuth credentials."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

_SHOP_DOMAIN = re.compile(r"^[a-z0-9][a-z0-9-]*\.myshopify\.com$")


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

    def get_verified_for_account(
        self, *, owner_id: str, account_id: str
    ) -> ShopifyAccountBinding | None: ...


class ShopifyAccountBindingService:
    """Create pending bindings and resolve only verified owner/account pairs.

    A pending binding is not proof of shop ownership and must never be used to
    resolve credentials or fetch merchant data.
    """

    def __init__(self, repository: ShopifyAccountBindingRepository) -> None:
        self.repository = repository

    def register_pending(
        self, *, owner_id: str, account_id: str, shop_domain: str
    ) -> ShopifyAccountBinding:
        if not owner_id.strip() or not account_id.strip():
            raise ValueError("owner and account IDs are required")
        normalized = shop_domain.strip().lower()
        if not _SHOP_DOMAIN.fullmatch(normalized):
            raise ValueError("invalid Shopify shop domain")
        return self.repository.create_pending(
            owner_id=owner_id, account_id=account_id, shop_domain=normalized
        )

    def get_verified_for_account(
        self, *, owner_id: str, account_id: str
    ) -> ShopifyAccountBinding | None:
        if not owner_id.strip() or not account_id.strip():
            raise ValueError("owner and account IDs are required")
        return self.repository.get_verified_for_account(
            owner_id=owner_id, account_id=account_id
        )
