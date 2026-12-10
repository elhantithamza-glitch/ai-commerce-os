"""Encrypted local token vault prototype for Shopify OAuth credentials."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.integrations.shopify.oauth import validate_shop_domain

_REQUIRED_FIELDS = {
    "access_token", "expires_in", "refresh_token", "refresh_token_expires_in", "scope",
}


class ShopifyTokenStoreError(RuntimeError):
    """Sanitized token storage error."""


class EncryptedShopifyTokenStore:
    """Encrypt token bundles before SQLite persistence; keep the Fernet key outside the DB."""

    def __init__(self, database_path: str | Path, encryption_key: str) -> None:
        if not encryption_key:
            raise ValueError("Shopify token encryption key is required")
        try:
            self._cipher = Fernet(encryption_key.encode("ascii"))
        except (ValueError, UnicodeEncodeError):
            raise ValueError("Shopify token encryption key is invalid") from None
        self.database_path = str(database_path)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    def _initialize(self) -> None:
        try:
            with self._connect() as connection:
                connection.execute(
                    """CREATE TABLE IF NOT EXISTS shopify_tokens (
                        shop_domain TEXT PRIMARY KEY,
                        encrypted_payload BLOB NOT NULL,
                        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                    )"""
                )
        except sqlite3.Error:
            raise ShopifyTokenStoreError("Could not initialize Shopify token storage") from None

    def save(self, shop_domain: str, token_bundle: dict[str, Any]) -> None:
        if not validate_shop_domain(shop_domain) or not isinstance(token_bundle, dict) or not _REQUIRED_FIELDS.issubset(token_bundle):
            raise ValueError("Shop domain and complete expiring token bundle are required")
        if any(not isinstance(token_bundle[field], str) or not token_bundle[field] for field in ("access_token", "refresh_token", "scope")):
            raise ValueError("Token values and granted scopes must be non-empty strings")
        if any(isinstance(token_bundle[field], bool) or not isinstance(token_bundle[field], int) or token_bundle[field] <= 0 for field in ("expires_in", "refresh_token_expires_in")):
            raise ValueError("Token expiry values must be positive integers")
        payload = json.dumps({field: token_bundle[field] for field in _REQUIRED_FIELDS}).encode()
        encrypted = self._cipher.encrypt(payload)
        try:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute(
                    """INSERT INTO shopify_tokens(shop_domain, encrypted_payload)
                       VALUES (?, ?)
                       ON CONFLICT(shop_domain) DO UPDATE SET
                         encrypted_payload=excluded.encrypted_payload,
                         updated_at=CURRENT_TIMESTAMP""",
                    (shop_domain, encrypted),
                )
        except sqlite3.Error:
            raise ShopifyTokenStoreError("Could not save Shopify tokens") from None

    def get(self, shop_domain: str) -> dict[str, Any] | None:
        try:
            with self._connect() as connection:
                row = connection.execute(
                    "SELECT encrypted_payload FROM shopify_tokens WHERE shop_domain = ?",
                    (shop_domain,),
                ).fetchone()
        except sqlite3.Error:
            raise ShopifyTokenStoreError("Could not read Shopify token storage") from None
        if row is None:
            return None
        try:
            payload = self._cipher.decrypt(row[0])
            result = json.loads(payload)
        except (InvalidToken, json.JSONDecodeError, TypeError):
            raise ShopifyTokenStoreError("Shopify token record could not be decrypted") from None
        if not isinstance(result, dict) or not _REQUIRED_FIELDS.issubset(result):
            raise ShopifyTokenStoreError("Shopify token record is invalid")
        return result

    def delete(self, shop_domain: str) -> bool:
        try:
            with self._connect() as connection:
                cursor = connection.execute(
                    "DELETE FROM shopify_tokens WHERE shop_domain = ?", (shop_domain,)
                )
                return cursor.rowcount > 0
        except sqlite3.Error:
            raise ShopifyTokenStoreError("Could not delete Shopify token record") from None
