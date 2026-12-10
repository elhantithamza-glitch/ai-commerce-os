"""Validated, environment-driven eBay configuration."""
from dataclasses import dataclass
import os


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
