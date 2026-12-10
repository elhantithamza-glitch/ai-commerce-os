import pytest

from app.services.accounts import StoreAccount, StoreAccountService


class MemoryAccountRepository:
    def __init__(self):
        self.accounts = {}

    def create(self, account):
        self.accounts[account.id] = account
        return account

    def list_for_owner(self, owner_id):
        return [a for a in self.accounts.values() if a.owner_id == owner_id]

    def set_status(self, owner_id, account_id, status):
        account = self.accounts.get(account_id)
        if not account or account.owner_id != owner_id:
            return False
        self.accounts[account_id] = StoreAccount(
            account.id, account.owner_id, account.platform, account.external_account_id,
            account.display_name, status,
        )
        return True


def test_accounts_are_scoped_to_owner_and_start_pending():
    repo = MemoryAccountRepository()
    service = StoreAccountService(repo)
    service.create(
        account_id="a1", owner_id="u1", platform="Shopify",
        external_account_id="shop-123", display_name="My shop",
    )
    service.create(
        account_id="a2", owner_id="u2", platform="etsy", external_account_id="etsy-456",
    )
    assert [a.id for a in service.list_for_owner("u1")] == ["a1"]
    assert service.list_for_owner("u1")[0].connection_status == "pending"


def test_account_creation_rejects_unknown_platform():
    service = StoreAccountService(MemoryAccountRepository())
    with pytest.raises(ValueError):
        service.create(
            account_id="a1", owner_id="u1", platform="unknown", external_account_id="x",
        )


def test_status_update_cannot_cross_owner_boundary():
    repo = MemoryAccountRepository()
    service = StoreAccountService(repo)
    service.create(
        account_id="a1", owner_id="u1", platform="ebay", external_account_id="seller-1",
    )
    assert service.set_status(owner_id="u2", account_id="a1", status="connected") is False
    assert service.list_for_owner("u1")[0].connection_status == "pending"
