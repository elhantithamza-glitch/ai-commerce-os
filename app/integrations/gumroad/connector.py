"""Read-only Gumroad API v2 connector."""
from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app.connectors.types import ConnectorStatus, ReadScope, StoreRecord, validate_limit
from app.integrations.gumroad.config import GumroadConfig

_BASE_URL = "https://api.gumroad.com/v2"


class GumroadAPIError(RuntimeError):
    """Sanitized Gumroad API failure."""

    def __init__(self, message: str, *, retryable: bool = False,
                 retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after


class GumroadConnector:
    """Read products and sales only; deliberately exposes no mutation methods."""

    platform = "gumroad"

    def __init__(
        self,
        config: GumroadConfig,
        *,
        transport: Callable[[str, dict[str, str], float], dict[str, Any]] | None = None,
        timeout: float = 15.0,
        max_retries: int = 2,
        retry_base_delay: float = 0.25,
    ) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        if isinstance(max_retries, bool) or not isinstance(max_retries, int) or not 0 <= max_retries <= 5:
            raise ValueError("max_retries must be an integer between 0 and 5")
        if not 0 <= retry_base_delay <= 5:
            raise ValueError("retry_base_delay must be between 0 and 5 seconds")
        self.config = config
        self._transport = transport or self._http_transport
        self.timeout = timeout
        self.max_retries = max_retries
        self.retry_base_delay = retry_base_delay
        self.scopes = frozenset(
            scope for scope, granted in (
                (ReadScope.PRODUCTS, "view_profile" in config.scopes),
                (ReadScope.ORDERS, "view_sales" in config.scopes),
                (ReadScope.SALES, "view_sales" in config.scopes),
            ) if granted
        )

    @property
    def status(self) -> ConnectorStatus:
        if not self.config.is_configured or not self.scopes:
            return ConnectorStatus.NOT_CONFIGURED
        return ConnectorStatus.READY

    def _http_transport(self, url: str, headers: dict[str, str],
                        timeout: float) -> dict[str, Any]:
        request = Request(url, headers=headers, method="GET")
        try:
            with urlopen(request, timeout=timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            retry_after = None
            try:
                retry_after = min(60.0, max(0.0, float(exc.headers.get("Retry-After", "0"))))
            except (TypeError, ValueError, AttributeError):
                pass
            raise GumroadAPIError(
                f"Gumroad API request failed (HTTP {exc.code})",
                retryable=exc.code == 429 or 500 <= exc.code <= 599,
                retry_after=retry_after,
            ) from None
        except (URLError, OSError, TimeoutError):
            raise GumroadAPIError("Gumroad API request failed (network error)", retryable=True) from None
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise GumroadAPIError("Gumroad API returned invalid JSON") from None
        if not isinstance(body, dict):
            raise GumroadAPIError("Gumroad API returned an invalid response")
        return body

    def _get(self, resource: str, params: dict[str, str]) -> dict[str, Any]:
        if resource not in {"products", "sales"}:
            raise ValueError("Unsupported Gumroad read resource")
        url = f"{_BASE_URL}/{resource}"
        if params:
            url = f"{url}?{urlencode(params)}"
        headers = {
            "Authorization": f"Bearer {self.config.access_token}",
            "Accept": "application/json",
        }
        for attempt in range(self.max_retries + 1):
            try:
                body = self._transport(url, headers, self.timeout)
                break
            except GumroadAPIError as exc:
                if not exc.retryable or attempt >= self.max_retries:
                    raise
                delay = exc.retry_after
                if delay is None:
                    delay = min(5.0, self.retry_base_delay * (2 ** attempt))
                time.sleep(delay)
        if body.get("success") is not True:
            raise GumroadAPIError("Gumroad rejected the read request")
        return body

    def _require(self, scope: ReadScope) -> None:
        if self.status is not ConnectorStatus.READY:
            raise RuntimeError("Gumroad connector is not configured and ready")
        if scope not in self.scopes:
            raise PermissionError(f"Gumroad scope is missing: {scope.value}")

    def list_products(self, *, limit: int = 50) -> list[StoreRecord]:
        validate_limit(limit)
        self._require(ReadScope.PRODUCTS)
        body = self._get("products", {})
        items = body.get("products")
        if not isinstance(items, list):
            raise GumroadAPIError("Gumroad products response is missing a products list")
        return [
            StoreRecord(self.platform, "product", str(item["id"]), item)
            for item in items[:limit]
            if isinstance(item, dict) and isinstance(item.get("id"), (str, int))
        ]

    def _list_sales(
        self, limit: int, *, after: str | None = None, before: str | None = None,
        product_id: str | None = None,
    ) -> list[dict[str, Any]]:
        validate_limit(limit)
        self._require(ReadScope.SALES)
        params: dict[str, str] = {}
        for key, value in (("after", after), ("before", before), ("product_id", product_id)):
            if value is not None:
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(f"{key} must be a non-empty string")
                params[key] = value
        items: list[dict[str, Any]] = []
        page_key: str | None = None
        seen_keys: set[str] = set()
        while len(items) < limit:
            request_params = dict(params)
            if page_key:
                request_params["page_key"] = page_key
            body = self._get("sales", request_params)
            page = body.get("sales")
            if not isinstance(page, list):
                raise GumroadAPIError("Gumroad sales response is missing a sales list")
            for item in page:
                if isinstance(item, dict):
                    items.append(item)
                    if len(items) >= limit:
                        break
            if len(items) >= limit or not page:
                break
            next_key = body.get("next_page_key")
            if not next_key:
                break
            if not isinstance(next_key, str) or next_key in seen_keys:
                raise GumroadAPIError("Gumroad pagination key is missing or repeated")
            seen_keys.add(next_key)
            page_key = next_key
        return items

    def list_orders(self, *, limit: int = 50) -> list[StoreRecord]:
        items = self._list_sales(limit)
        return [
            StoreRecord(self.platform, "order", str(item["id"]), item)
            for item in items if isinstance(item.get("id"), (str, int))
        ]

    def list_sales(
        self, *, limit: int = 50, after: str | None = None,
        before: str | None = None, product_id: str | None = None,
    ) -> list[StoreRecord]:
        items = self._list_sales(limit, after=after, before=before, product_id=product_id)
        return [
            StoreRecord(self.platform, "sale", str(item["id"]), item)
            for item in items if isinstance(item.get("id"), (str, int))
        ]
