"""eBay OAuth callback and refresh-token lifecycle."""
from __future__ import annotations

from typing import Any

from app.integrations.ebay.config import EBAY_READ_SCOPES
from app.integrations.ebay.oauth import EbayOAuthError, EbayTokenClient, verify_callback_state
from app.integrations.ebay.token_store import EncryptedEbayTokenStore


class EbayTokenLifecycle:
    """Store only approved read-only user tokens; never return token values."""

    def __init__(self, client: EbayTokenClient, store: EncryptedEbayTokenStore) -> None:
        self.client = client
        self.store = store

    @staticmethod
    def _validate(tokens: dict[str, Any], *, require_refresh: bool) -> None:
        if require_refresh and not isinstance(tokens.get("refresh_token"), str):
            raise EbayOAuthError("eBay did not return a refresh token")
        granted = tokens.get("scope")
        if not isinstance(granted, str) or not granted.split():
            raise EbayOAuthError("eBay token response is missing granted scopes")
        if not set(granted.split()).issubset(EBAY_READ_SCOPES):
            raise EbayOAuthError("eBay granted scopes include unapproved permissions")

    @staticmethod
    def _status(account_key: str, tokens: dict[str, Any]) -> dict[str, Any]:
        return {
            "account_key": account_key,
            "scope": tokens["scope"],
            "expires_in": tokens["expires_in"],
            "connected": True,
        }

    def complete_callback(
        self, query: dict[str, str], expected_state: str, account_key: str,
    ) -> dict[str, Any]:
        code = verify_callback_state(query, expected_state)
        tokens = self.client.exchange_code(code)
        self._validate(tokens, require_refresh=True)
        self._validate_account_scope(tokens)
        self.store.save(account_key, tokens)
        return self._status(account_key, tokens)

    def _validate_account_scope(self, tokens: dict[str, Any]) -> None:
        granted = set(tokens["scope"].split())
        requested = set(self.client.config.scopes)
        if not requested.issubset(granted):
            raise EbayOAuthError("eBay did not grant all requested read-only scopes")

    def refresh(self, account_key: str) -> dict[str, Any]:
        current = self.store.get(account_key)
        if current is None:
            raise LookupError("No eBay token bundle is stored for this account")
        rotated = self.client.refresh(current["refresh_token"])
        self._validate(rotated, require_refresh=False)
        self._validate_account_scope(rotated)
        replacement = {
            "access_token": rotated["access_token"],
            "refresh_token": rotated.get("refresh_token", current["refresh_token"]),
            "expires_in": rotated["expires_in"],
            "scope": rotated["scope"],
        }
        self.store.save(account_key, replacement)
        return self._status(account_key, replacement)
