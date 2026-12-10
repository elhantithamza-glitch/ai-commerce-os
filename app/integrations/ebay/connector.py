"""Read-only eBay Sell Inventory and Fulfillment API adapter."""
from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app.connectors.types import ConnectorStatus, ReadScope, StoreRecord, validate_limit
from app.integrations.ebay.config import EbayConfig


class EbayAPIError(RuntimeError):
    """Sanitized eBay API failure."""

    def __init__(self, message: str, *, retryable: bool = False,
                 retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after


class EbayConnector:
    """Read seller inventory and orders; expose no listing or order mutations."""

    platform = "ebay"

    def __init__(
        self, config: EbayConfig, access_token: str | None, *,
        marketplace_id: str = "EBAY_US",
        transport: Callable[[str, dict[str, str], float], dict[str, Any]] | None = None,
        timeout: float = 15.0, page_size: int = 50, max_retries: int = 2,
        retry_base_delay: float = 0.25,
    ) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        if isinstance(page_size, bool) or not isinstance(page_size, int) or not 1 <= page_size <= 100:
            raise ValueError("page_size must be an integer between 1 and 100")
        if isinstance(max_retries, bool) or not isinstance(max_retries, int) or not 0 <= max_retries <= 5:
            raise ValueError("max_retries must be an integer between 0 and 5")
        if not isinstance(marketplace_id, str) or not marketplace_id.startswith("EBAY_"):
            raise ValueError("A valid eBay marketplace ID is required")
        if not 0 <= retry_base_delay <= 5:
            raise ValueError("retry_base_delay must be between 0 and 5 seconds")
        self.config = config
        self.access_token = access_token
        self.marketplace_id = marketplace_id
        self._transport = transport or self._http_transport
        self.timeout = timeout
        self.page_size = page_size
        self.max_retries = max_retries
        self.retry_base_delay = retry_base_delay
        self.scopes = frozenset(
            scope for scope, granted in (
                (ReadScope.PRODUCTS, "https://api.ebay.com/oauth/api_scope/sell.inventory.readonly" in config.scopes),
                (ReadScope.ORDERS, "https://api.ebay.com/oauth/api_scope/sell.fulfillment.readonly" in config.scopes),
                (ReadScope.SALES, "https://api.ebay.com/oauth/api_scope/sell.fulfillment.readonly" in config.scopes),
            ) if granted
        )

    @property
    def status(self) -> ConnectorStatus:
        return (
            ConnectorStatus.READY
            if self.access_token and self.scopes
            else ConnectorStatus.NOT_CONFIGURED
        )

    def _http_transport(self, url: str, headers: dict[str, str],
                        timeout: float) -> dict[str, Any]:
        try:
            with urlopen(Request(url, headers=headers, method="GET"), timeout=timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            retry_after = None
            try:
                retry_after = min(60.0, max(0.0, float(exc.headers.get("Retry-After", "0"))))
            except (TypeError, ValueError, AttributeError):
                pass
            raise EbayAPIError(
                f"eBay API request failed (HTTP {exc.code})",
                retryable=exc.code == 429 or 500 <= exc.code <= 599,
                retry_after=retry_after,
            ) from None
        except (URLError, OSError, TimeoutError):
            raise EbayAPIError("eBay API request failed (network error)", retryable=True) from None
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise EbayAPIError("eBay API returned invalid JSON") from None
        if not isinstance(body, dict):
            raise EbayAPIError("eBay API returned an invalid response")
        return body

    def _get(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        if path not in {"/sell/inventory/v1/inventory_item", "/sell/fulfillment/v1/order"}:
            raise ValueError("Unsupported eBay read resource")
        url = f"{self.config.api_base_url}{path}?{urlencode(params)}"
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Accept": "application/json",
            "X-EBAY-C-MARKETPLACE-ID": self.marketplace_id,
        }
        for attempt in range(self.max_retries + 1):
            try:
                body = self._transport(url, headers, self.timeout)
                break
            except EbayAPIError as exc:
                if not exc.retryable or attempt >= self.max_retries:
                    raise
                delay = exc.retry_after
                if delay is None:
                    delay = min(5.0, self.retry_base_delay * (2 ** attempt))
                time.sleep(delay)
        return body

    def _require(self, scope: ReadScope) -> None:
        if self.status is not ConnectorStatus.READY:
            raise RuntimeError("eBay connector is not configured and ready")
        if scope not in self.scopes:
            raise PermissionError(f"eBay scope is missing: {scope.value}")

    def list_products(self, *, limit: int = 50) -> list[StoreRecord]:
        validate_limit(limit)
        self._require(ReadScope.PRODUCTS)
        body = self._get("/sell/inventory/v1/inventory_item", {"limit": str(min(limit, 100)), "offset": "0"})
        items = body.get("inventoryItems")
        if not isinstance(items, list):
            raise EbayAPIError("eBay inventory response is missing inventoryItems")
        return [
            StoreRecord(self.platform, "product", str(item["sku"]), item)
            for item in items[:limit]
            if isinstance(item, dict) and isinstance(item.get("sku"), str)
        ]

    def _list_orders(self, limit: int) -> list[dict[str, Any]]:
        validate_limit(limit)
        self._require(ReadScope.ORDERS)
        items: list[dict[str, Any]] = []
        offset = 0
        while len(items) < limit:
            page_limit = min(self.page_size, limit - len(items))
            body = self._get(
                "/sell/fulfillment/v1/order",
                {"limit": str(page_limit), "offset": str(offset)},
            )
            page = body.get("orders")
            if not isinstance(page, list):
                raise EbayAPIError("eBay orders response is missing orders")
            items.extend(item for item in page if isinstance(item, dict))
            if len(page) < page_limit:
                break
            offset += len(page)
        return items[:limit]

    def list_orders(self, *, limit: int = 50) -> list[StoreRecord]:
        return [
            StoreRecord(self.platform, "order", str(item["orderId"]), item)
            for item in self._list_orders(limit)
            if isinstance(item.get("orderId"), str)
        ]

    def list_sales(self, *, limit: int = 50) -> list[StoreRecord]:
        return [
            StoreRecord(self.platform, "sale", str(item["orderId"]), item)
            for item in self._list_orders(limit)
            if isinstance(item.get("orderId"), str)
        ]
