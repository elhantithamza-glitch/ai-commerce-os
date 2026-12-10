"""Owner-scoped store account management without handling OAuth secrets."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

_ALLOWED_PLATFORMS = frozenset({"shopify", "etsy", "gumroad", "ebay"})
_ALLOWED_STATUSES = frozenset({"pending", "connected", "disabled", "error"})


@dataclass(frozen=True, slots=True)
class StoreAccount:
    id: str
    owner_id: str
    platform: str
    external_account_id: str
    display_name: str | None
    connection_status: str


class StoreAccountRepository(Protocol):
    def create(self, account: StoreAccount) -> StoreAccount: ...
    def list_for_owner(self, owner_id: str) -> list[StoreAccount]: ...
    def set_status(self, owner_id: str, account_id: str, status: str) -> bool: ...


class StoreAccountService:
    def __init__(self, repository: StoreAccountRepository) -> None:
        self.repository = repository

    def create(self, *, account_id: str, owner_id: str, platform: str,
               external_account_id: str, display_name: str | None = None) -> StoreAccount:
        if not account_id.strip() or not owner_id.strip() or not external_account_id.strip():
            raise ValueError("account, owner, and external account IDs are required")
        normalized_platform = platform.strip().lower()
        if normalized_platform not in _ALLOWED_PLATFORMS:
            raise ValueError("unsupported commerce platform")
        return self.repository.create(StoreAccount(
            account_id, owner_id, normalized_platform, external_account_id,
            display_name, "pending",
        ))

    def list_for_owner(self, owner_id: str) -> list[StoreAccount]:
        if not owner_id or not owner_id.strip():
            raise ValueError("owner_id is required")
        return self.repository.list_for_owner(owner_id)

    def set_status(self, *, owner_id: str, account_id: str, status: str) -> bool:
        if not owner_id.strip() or not account_id.strip():
            raise ValueError("owner and account IDs are required")
        if status not in _ALLOWED_STATUSES:
            raise ValueError("unsupported account status")
        return self.repository.set_status(owner_id, account_id, status)
