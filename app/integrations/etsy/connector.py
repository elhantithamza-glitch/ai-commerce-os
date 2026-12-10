"""Read-only Etsy Open API v3 connector with bounded offset pagination."""
from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.connectors.types import ConnectorStatus, ReadScope, StoreRecord, validate_limit
from app.integrations.etsy.config import EtsyConfig


class EtsyAPIError(RuntimeError):
    """Sanitized Etsy API failure; never includes credentials or response headers."""

    def __init__(
        self, message: str, *, retryable: bool = False, retry_after: float | None = None
    ) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after


class EtsyConnector:
    platform = "etsy"

    def __init__(
        self,
        config: EtsyConfig,
        *,
        transport: Callable[[str, dict[str, str], float], dict[str, Any]] | None = None,
        timeout: float = 15.0,
        page_size: int = 100,
        max_retries: int = 2,
        retry_base_delay: float = 0.25,
    ) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        if isinstance(page_size, bool) or not isinstance(page_size, int) or not 1 <= page_size <= 100:
            raise ValueError("page_size must be an integer between 1 and 100")
        if isinstance(max_retries, bool) or not isinstance(max_retries, int) or not 0 <= max_retries <= 5:
            raise ValueError("max_retries must be an integer between 0 and 5")
        if not 0 <= retry_base_delay <= 5:
            raise ValueError("retry_base_delay must be between 0 and 5 seconds")
        self.config = config
        self._transport = transport or self._http_transport
        self.timeout = timeout
        self.page_size = page_size
        self.max_retries = max_retries
        self.retry_base_delay = retry_base_delay
        self.scopes = frozenset(
            scope for scope, granted in (
                (ReadScope.PRODUCTS, "listings_r" in config.scopes),
                (ReadScope.ORDERS, "transactions_r" in config.scopes),
                (ReadScope.SALES, "transactions_r" in config.scopes),
            ) if granted
        )

    @property
    def status(self) -> ConnectorStatus:
        if not self.config.is_configured or not self.scopes:
            return ConnectorStatus.NOT_CONFIGURED
        return ConnectorStatus.READY

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": f"{self.config.api_keystring}:{self.config.shared_secret}",
            "Authorization": f"Bearer {self.config.access_token}",
            "Accept": "application/json",
        }

    def _http_transport(
        self, url: str, headers: dict[str, str], timeout: float
    ) -> dict[str, Any]:
        request = Request(url, headers=headers, method="GET")
        try:
            with urlopen(request, timeout=timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            retry_after = None
            try:
                retry_after = min(5.0, max(0.0, float(exc.headers.get("Retry-After", "0"))))
            except (TypeError, ValueError, AttributeError):
                pass
            retryable = exc.code == 429 or 500 <= exc.code <= 599
            raise EtsyAPIError(
                f"Etsy API request failed (HTTP {exc.code})",
                retryable=retryable,
                retry_after=retry_after,
            ) from None
        except (URLError, OSError, TimeoutError):
            raise EtsyAPIError("Etsy API request failed (network error)", retryable=True) from None
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise EtsyAPIError("Etsy API returned an invalid JSON response") from None
        if not isinstance(body, dict):
            raise EtsyAPIError("Etsy API returned an invalid response")
        return body

    def _list(self, resource: str, limit: int, required_scope: ReadScope) -> list[dict[str, Any]]:
        validate_limit(limit)
        if self.status is not ConnectorStatus.READY:
            raise RuntimeError("Etsy connector is not configured and ready")
        if required_scope not in self.scopes:
            raise PermissionError(f"Etsy scope is missing: {required_scope.value}")
        if resource not in {"listings", "receipts"}:
            raise ValueError("Unsupported Etsy read resource")
        path = f"https://api.etsy.com/v3/application/shops/{self.config.shop_id}/{resource}"
        headers = self._headers()
        results: list[dict[str, Any]] = []
        offset = 0
        while len(results) < limit:
            page_limit = min(self.page_size, limit - len(results))
            url = f"{path}?limit={page_limit}&offset={offset}"
            for attempt in range(self.max_retries + 1):
                try:
                    body = self._transport(url, headers, self.timeout)
                    break
                except EtsyAPIError as exc:
                    if not exc.retryable or attempt >= self.max_retries:
                        raise
                    delay = exc.retry_after
                    if delay is None:
                        delay = min(5.0, self.retry_base_delay * (2 ** attempt))
                    time.sleep(delay)
            page = body.get("results")
            if not isinstance(page, list):
                raise EtsyAPIError("Etsy API response is missing a results list")
            for item in page:
                if isinstance(item, dict):
                    results.append(item)
                    if len(results) >= limit:
                        break
            if len(page) < page_limit or not page:
                break
            offset += len(page)
            if offset > 12000:
                break
        return results

    def list_products(self, *, limit: int = 50) -> list[StoreRecord]:
        items = self._list("listings", limit, ReadScope.PRODUCTS)
        return [
            StoreRecord(self.platform, "product", str(item["listing_id"]), item)
            for item in items if isinstance(item.get("listing_id"), int)
        ]

    def list_orders(self, *, limit: int = 50) -> list[StoreRecord]:
        items = self._list("receipts", limit, ReadScope.ORDERS)
        return [
            StoreRecord(self.platform, "order", str(item["receipt_id"]), item)
            for item in items if isinstance(item.get("receipt_id"), int)
        ]

    def list_sales(self, *, limit: int = 50) -> list[StoreRecord]:
        items = self._list("receipts", limit, ReadScope.SALES)
        return [
            StoreRecord(
                self.platform, "sale", str(item["receipt_id"]),
                {
                    "created_timestamp": item.get("created_timestamp"),
                    "was_paid": item.get("is_paid"),
                    "grandtotal": item.get("grandtotal"),
                    "subtotal": item.get("subtotal"),
                    "currency": item.get("currency"),
                    "status": item.get("status"),
                },
            )
            for item in items if isinstance(item.get("receipt_id"), int)
        ]
