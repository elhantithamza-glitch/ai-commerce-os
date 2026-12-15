import pytest

from app.services.shopify_bindings import (
    ShopifyAccountBinding,
    ShopifyAccountBindingService,
)


class MemoryBindingRepository:
    def __init__(self):
        self.accounts = {("tenant-a", "shop-a"): "shopify"}
        self.bindings = {}

    def create_pending(self, *, owner_id, account_id, shop_domain):
        if self.accounts.get((owner_id, account_id)) != "shopify":
            raise ValueError("Shopify account not found for authenticated tenant")
        if any(b.shop_domain == shop_domain for b in self.bindings.values()):
            raise ValueError("shop domain already bound")
        binding = ShopifyAccountBinding(account_id, owner_id, shop_domain, "pending", None)
        self.bindings[(owner_id, account_id)] = binding
        return binding

    def mark_verified(self, *, owner_id, account_id, shop_domain):
        key = (owner_id, account_id)
        binding = self.bindings.get(key)
        if binding is None or binding.shop_domain != shop_domain or binding.verification_status != "pending":
            raise LookupError("Pending Shopify binding not found for authenticated tenant")
        verified = ShopifyAccountBinding(
            account_id, owner_id, shop_domain, "verified", "test-timestamp"
        )
        self.bindings[key] = verified
        return verified

    def get_verified_for_account(self, *, owner_id, account_id):
        binding = self.bindings.get((owner_id, account_id))
        if binding and binding.verification_status == "verified":
            return binding
        return None


def test_register_pending_normalizes_shop_domain_and_does_not_verify():
    service = ShopifyAccountBindingService(MemoryBindingRepository())
    binding = service.register_pending(
        owner_id="tenant-a", account_id="shop-a", shop_domain=" My-Shop.MYSHOPIFY.COM "
    )
    assert binding.shop_domain == "my-shop.myshopify.com"
    assert binding.verification_status == "pending"
    assert binding.verified_at is None


@pytest.mark.parametrize("domain", [
    "", "https://my-shop.myshopify.com", "my-shop.example.com",
    "my shop.myshopify.com", "my-shop.myshopify.com/path",
    "-my-shop.myshopify.com", "my-shop-.myshopify.com", "a--.myshopify.com",
])
def test_register_pending_rejects_invalid_shop_domains(domain):
    service = ShopifyAccountBindingService(MemoryBindingRepository())
    with pytest.raises(ValueError, match="invalid Shopify shop domain"):
        service.register_pending(owner_id="tenant-a", account_id="shop-a", shop_domain=domain)


def test_verified_resolution_is_fail_closed_for_pending_or_other_tenant():
    service = ShopifyAccountBindingService(MemoryBindingRepository())
    service.register_pending(
        owner_id="tenant-a", account_id="shop-a", shop_domain="my-shop.myshopify.com"
    )
    assert service.get_verified_for_account(owner_id="tenant-a", account_id="shop-a") is None
    assert service.get_verified_for_account(owner_id="tenant-b", account_id="shop-a") is None


def test_only_exact_pending_binding_can_be_marked_verified():
    repository = MemoryBindingRepository()
    service = ShopifyAccountBindingService(repository)
    service.register_pending(
        owner_id="tenant-a", account_id="shop-a", shop_domain="my-shop.myshopify.com"
    )
    with pytest.raises(LookupError):
        service.mark_verified(
            owner_id="tenant-b", account_id="shop-a", shop_domain="my-shop.myshopify.com"
        )
    with pytest.raises(LookupError):
        service.mark_verified(
            owner_id="tenant-a", account_id="shop-a", shop_domain="other.myshopify.com"
        )
    verified = service.mark_verified(
        owner_id="tenant-a", account_id="shop-a", shop_domain="my-shop.myshopify.com"
    )
    assert verified.verification_status == "verified"
    assert service.get_verified_for_account(
        owner_id="tenant-a", account_id="shop-a"
    ) == verified


def test_empty_owner_or_account_is_rejected():
    service = ShopifyAccountBindingService(MemoryBindingRepository())
    with pytest.raises(ValueError):
        service.register_pending(owner_id="", account_id="shop-a", shop_domain="my-shop.myshopify.com")
    with pytest.raises(ValueError):
        service.get_verified_for_account(owner_id="tenant-a", account_id=" ")
