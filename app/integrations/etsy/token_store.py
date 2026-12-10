"""Encrypted local token vault prototype for Etsy OAuth credentials."""
# ruff: noqa: I001

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken


_REQUIRED_FIELDS = {"access_token", "refresh_token", "expires_in", "scope"}


class EtsyTokenStoreError(RuntimeError):
    """Sanitized Etsy token storage failure."""


class EncryptedEtsyTokenStore:
    """Encrypt rotating Etsy token pairs before SQLite persistence."""

    def __init__(self, database_path: str | Path, encryption_key: str) -> None:
        if not encryption_key:
            raise ValueError("Etsy token encryption key is required")
        try:
            self._cipher = Fernet(encryption_key.encode("ascii"))
        except (ValueError, UnicodeEncodeError):
            raise ValueError("Etsy token encryption key is invalid") from None
        self.database_path = str(database_path)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.execute("PRAGMA journal_mode=WAL")
        return connection

    def _initialize(self) -> None:
        try:
            with self._connect() as connection:
                connection.execute(
                    """CREATE TABLE IF NOT EXISTS etsy_tokens (
                        shop_id INTEGER PRIMARY KEY,
                        encrypted_payload BLOB NOT NULL,
                        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                    )"""
                )
        except sqlite3.Error:
            raise EtsyTokenStoreError("Could not initialize Etsy token storage") from None

    def save(self, shop_id: int, token_bundle: dict[str, Any]) -> None:
        if isinstance(shop_id, bool) or not isinstance(shop_id, int) or shop_id <= 0:
            raise ValueError("A positive numeric Etsy shop ID is required")
        if not isinstance(token_bundle, dict) or not _REQUIRED_FIELDS.issubset(token_bundle):
            raise ValueError("A complete Etsy token bundle is required")
        if any(not isinstance(token_bundle[key], str) or not token_bundle[key]
               for key in ("access_token", "refresh_token", "scope")):
            raise ValueError("Etsy token values and scopes must be non-empty strings")
        expires = token_bundle["expires_in"]
        if isinstance(expires, bool) or not isinstance(expires, int) or expires <= 0:
            raise ValueError("Etsy token expiry must be a positive integer")
        payload = json.dumps({key: token_bundle[key] for key in _REQUIRED_FIELDS}).encode()
        encrypted = self._cipher.encrypt(payload)
        try:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute(
                    """INSERT INTO etsy_tokens(shop_id, encrypted_payload)
                       VALUES (?, ?)
                       ON CONFLICT(shop_id) DO UPDATE SET
                         encrypted_payload=excluded.encrypted_payload,
                         updated_at=CURRENT_TIMESTAMP""",
                    (shop_id, encrypted),
                )
        except sqlite3.Error:
            raise EtsyTokenStoreError("Could not save Etsy tokens") from None

    def get(self, shop_id: int) -> dict[str, Any] | None:
        try:
            with self._connect() as connection:
                row = connection.execute(
                    "SELECT encrypted_payload FROM etsy_tokens WHERE shop_id = ?",
                    (shop_id,),
                ).fetchone()
        except sqlite3.Error:
            raise EtsyTokenStoreError("Could not read Etsy token storage") from None
        if row is None:
            return None
        try:
            result = json.loads(self._cipher.decrypt(row[0]))
        except (InvalidToken, json.JSONDecodeError, TypeError):
            raise EtsyTokenStoreError("Etsy token record could not be decrypted") from None
        if not isinstance(result, dict) or not _REQUIRED_FIELDS.issubset(result):
            raise EtsyTokenStoreError("Etsy token record is invalid")
        return result

    def delete(self, shop_id: int) -> bool:
        try:
            with self._connect() as connection:
                cursor = connection.execute(
                    "DELETE FROM etsy_tokens WHERE shop_id = ?", (shop_id,)
                )
                return cursor.rowcount > 0
        except sqlite3.Error:
            raise EtsyTokenStoreError("Could not delete Etsy token record") from None
