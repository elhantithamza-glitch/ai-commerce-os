"""Encrypted local vault for eBay user access and refresh tokens."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken


class EbayTokenStoreError(RuntimeError):
    """Sanitized eBay token storage failure."""


class EncryptedEbayTokenStore:
    """Persist the eBay token bundle encrypted at rest."""

    def __init__(self, database_path: str | Path, encryption_key: str) -> None:
        if not encryption_key:
            raise ValueError("eBay token encryption key is required")
        try:
            self._cipher = Fernet(encryption_key.encode("ascii"))
        except (ValueError, UnicodeEncodeError):
            raise ValueError("eBay token encryption key is invalid") from None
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
                    """CREATE TABLE IF NOT EXISTS ebay_tokens (
                        account_key TEXT PRIMARY KEY,
                        encrypted_payload BLOB NOT NULL,
                        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                    )"""
                )
        except sqlite3.Error:
            raise EbayTokenStoreError("Could not initialize eBay token storage") from None

    def save(self, account_key: str, tokens: dict[str, Any]) -> None:
        required = {"access_token", "refresh_token", "expires_in", "scope"}
        if not isinstance(account_key, str) or not account_key.strip():
            raise ValueError("eBay account key is required")
        if not isinstance(tokens, dict) or not required.issubset(tokens):
            raise ValueError("A complete eBay token bundle is required")
        if any(not isinstance(tokens[key], str) or not tokens[key]
               for key in ("access_token", "refresh_token", "scope")):
            raise ValueError("eBay token values and scopes must be non-empty strings")
        expires = tokens["expires_in"]
        if isinstance(expires, bool) or not isinstance(expires, int) or expires <= 0:
            raise ValueError("eBay token expiry must be a positive integer")
        encrypted = self._cipher.encrypt(
            json.dumps({key: tokens[key] for key in required}).encode("utf-8")
        )
        try:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute(
                    """INSERT INTO ebay_tokens(account_key, encrypted_payload)
                       VALUES (?, ?)
                       ON CONFLICT(account_key) DO UPDATE SET
                         encrypted_payload=excluded.encrypted_payload,
                         updated_at=CURRENT_TIMESTAMP""",
                    (account_key, encrypted),
                )
        except sqlite3.Error:
            raise EbayTokenStoreError("Could not save eBay tokens") from None

    def get(self, account_key: str) -> dict[str, Any] | None:
        try:
            with self._connect() as connection:
                row = connection.execute(
                    "SELECT encrypted_payload FROM ebay_tokens WHERE account_key = ?",
                    (account_key,),
                ).fetchone()
        except sqlite3.Error:
            raise EbayTokenStoreError("Could not read eBay token storage") from None
        if row is None:
            return None
        try:
            result = json.loads(self._cipher.decrypt(row[0]))
        except (InvalidToken, json.JSONDecodeError, TypeError):
            raise EbayTokenStoreError("eBay token record could not be decrypted") from None
        if not isinstance(result, dict) or not {"access_token", "refresh_token", "expires_in", "scope"}.issubset(result):
            raise EbayTokenStoreError("eBay token record is invalid")
        return result

    def delete(self, account_key: str) -> bool:
        try:
            with self._connect() as connection:
                cursor = connection.execute(
                    "DELETE FROM ebay_tokens WHERE account_key = ?", (account_key,)
                )
                return cursor.rowcount > 0
        except sqlite3.Error:
            raise EbayTokenStoreError("Could not delete eBay token record") from None
