"""Validated, environment-driven eBay OAuth configuration."""
from __future__ import annotations

import os
from dataclasses import dataclass

EBAY_READ_SCOPES = frozenset({
    "https://api.ebay.com/oauth/api_scope/sell.inventory.readonly",
    "https://api.ebay.com/oauth/api_scope/sell.fulfillment.readonly",
    "https://api.ebay.com/oauth/api_scope/sell.account.readonly",
})


@dataclass(frozen=True, slots=True)
class EbayConfig:
    environment: str
    client_id: str | None
    client_secret: str | None
    redirect_uri: str | None
    scopes: tuple[str, ...]

    @classmethod
    def from_env(cls) -> "EbayConfig":
        environment = os.getenv("EBAY_ENVIRONMENT", "sandbox").lower()
        if environment not in {"sandbox", "production"}:
            raise ValueError("EBAY_ENVIRONMENT must be sandbox or production")
        scopes = tuple(s for s in os.getenv("EBAY_SCOPES", "").split() if s)
        if len(set(scopes)) != len(scopes):
            raise ValueError("EBAY_SCOPES must not contain duplicates")
        if any(scope not in EBAY_READ_SCOPES for scope in scopes):
            raise ValueError("Only approved eBay read-only scopes are allowed")
        return cls(
            environment=environment,
            client_id=os.getenv("EBAY_CLIENT_ID") or None,
            client_secret=os.getenv("EBAY_CLIENT_SECRET") or None,
            redirect_uri=os.getenv("EBAY_REDIRECT_URI") or None,
            scopes=scopes,
        )

    @property
    def is_configured(self) -> bool:
        return all((self.client_id, self.client_secret, self.redirect_uri, self.scopes))

    @property
    def api_base_url(self) -> str:
        return (
            "https://api.sandbox.ebay.com"
            if self.environment == "sandbox"
            else "https://api.ebay.com"
        )

    @property
    def identity_base_url(self) -> str:
        return self.api_base_url
