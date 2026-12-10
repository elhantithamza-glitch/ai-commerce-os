"""Environment- and encrypted-vault-backed Gumroad API configuration."""
from __future__ import annotations

import os
from dataclasses import dataclass

from app.integrations.gumroad.token_store import EncryptedGumroadTokenStore


@dataclass(frozen=True, slots=True)
class GumroadConfig:
    access_token: str | None
    scopes: frozenset[str] = frozenset()

    @classmethod
    def from_env(cls) -> GumroadConfig:
        return cls(
            access_token=(os.getenv("GUMROAD_ACCESS_TOKEN") or "").strip() or None,
            scopes=frozenset(
                scope for scope in (os.getenv("GUMROAD_SCOPES") or "").split() if scope
            ),
        )

    @classmethod
    def from_encrypted_store(
        cls,
        store: EncryptedGumroadTokenStore,
        account_key: str,
        scopes: frozenset[str],
    ) -> GumroadConfig:
        """Build a connector config using the encrypted vault, not plaintext env."""
        token = store.get(account_key)
        return cls(access_token=token, scopes=scopes)

    @property
    def is_configured(self) -> bool:
        return bool(self.access_token)
