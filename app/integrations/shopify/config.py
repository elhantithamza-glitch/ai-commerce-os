"""Environment-driven Shopify connector configuration."""
# ruff: noqa: I001
from __future__ import annotations

import os
import re
from dataclasses import dataclass


_SHOP_DOMAIN = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.myshopify\.com$")


@dataclass(frozen=True, slots=True)
class ShopifyConfig:
    shop_domain: str | None
    access_token: str | None
    api_version: str = "2026-10"
    scopes: frozenset[str] = frozenset()

    @classmethod
    def from_env(cls) -> ShopifyConfig:
        domain = (os.getenv("SHOPIFY_SHOP_DOMAIN") or "").strip().lower() or None
        token = os.getenv("SHOPIFY_ACCESS_TOKEN") or None
        scopes = frozenset(s for s in (os.getenv("SHOPIFY_SCOPES") or "").split() if s)
        return cls(
            shop_domain=domain,
            access_token=token,
            api_version=os.getenv("SHOPIFY_API_VERSION", "2026-10").strip(),
            scopes=scopes,
        )

    @property
    def is_configured(self) -> bool:
        return bool(
            self.shop_domain
            and _SHOP_DOMAIN.fullmatch(self.shop_domain)
            and self.access_token
            and self.api_version
        )
