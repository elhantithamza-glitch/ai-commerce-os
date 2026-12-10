"""Environment-driven Etsy Open API configuration."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class EtsyConfig:
    api_keystring: str | None
    shared_secret: str | None
    access_token: str | None
    shop_id: int | None
    scopes: frozenset[str] = frozenset()

    @classmethod
    def from_env(cls) -> EtsyConfig:
        raw_shop_id = (os.getenv("ETSY_SHOP_ID") or "").strip()
        try:
            shop_id = int(raw_shop_id) if raw_shop_id else None
        except ValueError:
            shop_id = None
        return cls(
            api_keystring=(os.getenv("ETSY_API_KEYSTRING") or "").strip() or None,
            shared_secret=(os.getenv("ETSY_SHARED_SECRET") or "").strip() or None,
            access_token=(os.getenv("ETSY_ACCESS_TOKEN") or "").strip() or None,
            shop_id=shop_id,
            scopes=frozenset(
                scope for scope in (os.getenv("ETSY_SCOPES") or "").split() if scope
            ),
        )

    @property
    def is_configured(self) -> bool:
        return bool(
            self.api_keystring and self.shared_secret and self.access_token
            and isinstance(self.shop_id, int) and not isinstance(self.shop_id, bool)
            and self.shop_id > 0
        )
