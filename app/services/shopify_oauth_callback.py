"""Orchestrate secure completion of a Shopify OAuth callback."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from app.integrations.shopify.oauth import (
    ShopifyOAuthError,
    ShopifyTokenClient,
    verify_oauth_callback,
)

_REQUIRED_SCOPES = frozenset({"read_products", "read_orders"})
_ALLOWED_SCOPES = _REQUIRED_SCOPES


class OAuthStateConsumer(Protocol):
    def consume(
        self, *, owner_id: str, account_id: str, shop_domain: str, state: str
    ) -> bool: ...


class ShopifyCredentialWriter(Protocol):
    def save_for_account(
        self, *, owner_id: str, account_id: str, shop_domain: str,
        token_bundle: dict[str, Any], oauth_state: str,
    ) -> None: ...

    def delete_for_account(self, *, owner_id: str, account_id: str) -> bool: ...


class ShopifyBindingVerifier(Protocol):
    def mark_verified(
        self, *, owner_id: str, account_id: str, shop_domain: str
    ): ...


@dataclass(frozen=True, slots=True)
class ShopifyOAuthConnectionResult:
    owner_id: str
    account_id: str
    shop_domain: str
    granted_scopes: frozenset[str]
    verification_status: str


class ShopifyOAuthCallbackService:
    """Validate HMAC/state, exchange tokens, persist credentials, then verify binding."""

    def __init__(
        self,
        *,
        client_secret: str,
        token_client: ShopifyTokenClient,
        state_store: OAuthStateConsumer,
        credential_store: ShopifyCredentialWriter,
        binding_service: ShopifyBindingVerifier,
    ) -> None:
        if not client_secret:
            raise ValueError("Shopify OAuth client secret is required")
        self._client_secret = client_secret
        self._token_client = token_client
        self._state_store = state_store
        self._credential_store = credential_store
        self._binding_service = binding_service

    def complete(
        self, *, owner_id: str, account_id: str, query: dict[str, str]
    ) -> ShopifyOAuthConnectionResult:
        if not owner_id.strip() or not account_id.strip():
            raise ValueError("owner and account IDs are required")

        # Shopify HMAC authenticates the callback first; the state store then
        # verifies that this high-entropy state belongs to this exact tenant.
        shop_domain = verify_oauth_callback(query, self._client_secret, None)
        state = query.get("state", "")
        if not self._state_store.consume(
            owner_id=owner_id, account_id=account_id,
            shop_domain=shop_domain, state=state,
        ):
            raise ShopifyOAuthError("OAuth state is invalid, expired, or already used")

        token_bundle = self._token_client.exchange_code(
            shop_domain, query["code"]
        )
        raw_scopes = token_bundle.get("scope")
        if not isinstance(raw_scopes, str):
            raise ShopifyOAuthError("Shopify granted scopes are missing")
        granted_scopes = frozenset(
            scope for scope in raw_scopes.replace(",", " ").split() if scope
        )
        if not _REQUIRED_SCOPES.issubset(granted_scopes) or not granted_scopes.issubset(
            _ALLOWED_SCOPES
        ):
            raise ShopifyOAuthError("Shopify granted scopes are not approved")

        self._credential_store.save_for_account(
            owner_id=owner_id,
            account_id=account_id,
            shop_domain=shop_domain,
            token_bundle=token_bundle,
            oauth_state=state,
        )
        try:
            binding = self._binding_service.mark_verified(
                owner_id=owner_id, account_id=account_id, shop_domain=shop_domain
            )
        except Exception:
            # Keep the account fail-closed if binding verification cannot finish.
            self._credential_store.delete_for_account(
                owner_id=owner_id, account_id=account_id
            )
            raise

        return ShopifyOAuthConnectionResult(
            owner_id=owner_id,
            account_id=account_id,
            shop_domain=shop_domain,
            granted_scopes=granted_scopes,
            verification_status=binding.verification_status,
        )


class OAuthStateIdentityResolver(Protocol):
    def resolve_identity(
        self, *, shop_domain: str, state: str
    ) -> tuple[str, str] | None: ...


# Add this method to ShopifyOAuthCallbackService through a small subclass-free
# helper so the HTTP layer never trusts owner/account identifiers from a URL.
def complete_shopify_callback_from_state(
    service: ShopifyOAuthCallbackService,
    identity_resolver: OAuthStateIdentityResolver,
    *,
    query: dict[str, str],
) -> ShopifyOAuthConnectionResult:
    """Authenticate Shopify's signed callback, resolve its tenant, then consume state."""
    shop_domain = verify_oauth_callback(query, service._client_secret, None)
    identity = identity_resolver.resolve_identity(
        shop_domain=shop_domain, state=query.get("state", "")
    )
    if identity is None:
        raise ShopifyOAuthError("OAuth state is invalid, expired, or already used")
    owner_id, account_id = identity
    return service.complete(owner_id=owner_id, account_id=account_id, query=query)
