import pytest

from app.integrations.ebay.config import EbayConfig


def test_defaults_to_sandbox(monkeypatch):
    for key in ("EBAY_ENVIRONMENT", "EBAY_CLIENT_ID", "EBAY_CLIENT_SECRET", "EBAY_REDIRECT_URI", "EBAY_SCOPES"):
        monkeypatch.delenv(key, raising=False)
    config = EbayConfig.from_env()
    assert config.environment == "sandbox"
    assert config.is_configured is False


def test_rejects_unknown_environment(monkeypatch):
    monkeypatch.setenv("EBAY_ENVIRONMENT", "live-ish")
    with pytest.raises(ValueError):
        EbayConfig.from_env()
