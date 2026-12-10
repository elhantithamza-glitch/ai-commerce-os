"""Orchestration for Etsy OAuth callbacks and encrypted token rotation."""
from __future__ import annotations

from typing import Any

from app.integrations.etsy.oauth import EtsyOAuthError, EtsyTokenClient, verify_callback_state
from app.integrations.etsy.token_store import EncryptedEtsyTokenStore

_REQUIRED_SCOPES = frozenset({"listings_r", "transactions_r"})
_ALLOWED_SCOPES = frozenset({"listings_r", "transactions_r", "shops_r"})


class EtsyTokenLifecycle:
    """Persist only approved read-only OAuth tokens; never return credentials."""

    def __init__(self, client: EtsyTokenClient, store: EncryptedEtsyTokenStore) -> None:
        self.client = client
        self.store = store

    @staticmethod
    def _validate_scopes(token_bundle: dict[str, Any]) -> None:
        granted = set(token_bundle["scope"].split())
        if not _REQUIRED_SCOPES.issubset(granted) or not granted.issubset(_ALLOWED_SCOPES):
            raise EtsyOAuthError("Etsy granted scopes do not match approved read-only permissions")

    @staticmethod
    def _status(shop_id: int, token_bundle: dict[str, Any]) -> dict[str, Any]:
        return {"shop_id": shop_id, "scope": token_bundle["scope"],
                "expires_in": token_bundle["expires_in"], "connected": True}

    def complete_callback(
        self, query: dict[str, str], expected_state: str, code_verifier: str,
        redirect_uri: str, shop_id: int,
    ) -> dict[str, Any]:
        code = verify_callback_state(query, expected_state)
        tokens = self.client.exchange_code(code, code_verifier, redirect_uri)
        self._validate_scopes(tokens)
        self.store.save(shop_id, tokens)
        return self._status(shop_id, tokens)

    def refresh(self, shop_id: int) -> dict[str, Any]:
        current = self.store.get(shop_id)
        if current is None:
            raise LookupError("No Etsy token pair is stored for this shop")
        # Etsy rotates refresh tokens. Persist the returned pair as one encrypted,
        # atomic replacement; never fall back to the now-consumed old refresh token.
        rotated = self.client.refresh(current["refresh_token"])
        self._validate_scopes(rotated)
        self.store.save(shop_id, rotated)
        return self._status(shop_id, rotated)
