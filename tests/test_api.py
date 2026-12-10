from fastapi.testclient import TestClient

from app.api.app import create_app
from app.connectors.registry import ConnectorRegistry
from app.connectors.types import ConnectorStatus


class ReadyConnector:
    platform = "shopify"
    status = ConnectorStatus.READY
    scopes = frozenset()


def test_health_is_public_and_returns_ok(monkeypatch):
    monkeypatch.delenv("AI_COMMERCE_API_TOKEN", raising=False)
    client = TestClient(create_app(ConnectorRegistry()))
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_connector_status_requires_bearer_token(monkeypatch):
    monkeypatch.setenv("AI_COMMERCE_API_TOKEN", "test-secret")
    registry = ConnectorRegistry()
    registry.register(ReadyConnector())
    client = TestClient(create_app(registry))

    assert client.get("/v1/connectors").status_code == 401
    response = client.get(
        "/v1/connectors", headers={"Authorization": "Bearer test-secret"}
    )
    assert response.status_code == 200
    assert response.json() == {"connectors": {"shopify": {"status": "ready"}}}


def test_api_fails_closed_when_token_not_configured(monkeypatch):
    monkeypatch.delenv("AI_COMMERCE_API_TOKEN", raising=False)
    client = TestClient(create_app(ConnectorRegistry()))
    response = client.get(
        "/v1/connectors", headers={"Authorization": "Bearer anything"}
    )
    assert response.status_code == 503


import base64
import hashlib
import hmac
import json
import time

from app.services.accounts import StoreAccount, StoreAccountService


class MemoryAccountRepository:
    def __init__(self):
        self.items = {}

    def create(self, account):
        self.items[account.id] = account
        return account

    def list_for_owner(self, owner_id):
        return [item for item in self.items.values() if item.owner_id == owner_id]

    def set_status(self, owner_id, account_id, status):
        item = self.items.get(account_id)
        if item is None or item.owner_id != owner_id:
            return False
        self.items[account_id] = StoreAccount(
            item.id, item.owner_id, item.platform, item.external_account_id,
            item.display_name, status,
        )
        return True


def make_jwt(secret, subject, expires=None):
    def encode(value):
        raw = json.dumps(value, separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    header = encode({"alg": "HS256", "typ": "JWT"})
    payload = encode({"sub": subject, "exp": expires or time.time() + 300})
    signing = f"{header}.{payload}".encode()
    signature = base64.urlsafe_b64encode(
        hmac.new(secret.encode(), signing, hashlib.sha256).digest()
    ).rstrip(b"=").decode()
    return f"{header}.{payload}.{signature}"


def test_account_api_is_owner_scoped_and_uses_verified_subject(monkeypatch):
    secret = "test-signing-secret-at-least-32-bytes"
    monkeypatch.setenv("AI_COMMERCE_JWT_SECRET", secret)
    service = StoreAccountService(MemoryAccountRepository())
    service.create(
        account_id="existing", owner_id="user-b", platform="etsy",
        external_account_id="shop-b",
    )
    client = TestClient(create_app(ConnectorRegistry(), service))
    token = make_jwt(secret, "user-a")
    response = client.get("/v1/accounts", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200, response.text
    assert response.json() == {"accounts": []}


def test_account_api_create_uses_token_subject_not_request_owner(monkeypatch):
    secret = "test-signing-secret-at-least-32-bytes"
    monkeypatch.setenv("AI_COMMERCE_JWT_SECRET", secret)
    service = StoreAccountService(MemoryAccountRepository())
    client = TestClient(create_app(ConnectorRegistry(), service))
    token = make_jwt(secret, "trusted-user")
    response = client.post(
        "/v1/accounts",
        headers={"Authorization": f"Bearer {token}"},
        json={"platform": "shopify", "external_account_id": "shop-1"},
    )
    assert response.status_code == 201
    assert response.json()["connection_status"] == "pending"
    assert [a.owner_id for a in service.list_for_owner("trusted-user")] == ["trusted-user"]


def test_account_api_hides_foreign_account_on_status_update(monkeypatch):
    secret = "test-signing-secret-at-least-32-bytes"
    monkeypatch.setenv("AI_COMMERCE_JWT_SECRET", secret)
    service = StoreAccountService(MemoryAccountRepository())
    service.create(
        account_id="foreign", owner_id="other-user", platform="ebay",
        external_account_id="seller-9",
    )
    client = TestClient(create_app(ConnectorRegistry(), service))
    token = make_jwt(secret, "trusted-user")
    response = client.patch(
        "/v1/accounts/foreign/status",
        headers={"Authorization": f"Bearer {token}"},
        json={"status": "connected"},
    )
    assert response.status_code == 404
    assert service.list_for_owner("other-user")[0].connection_status == "pending"


def test_user_auth_rejects_expired_or_tampered_jwt(monkeypatch):
    secret = "test-signing-secret-at-least-32-bytes"
    monkeypatch.setenv("AI_COMMERCE_JWT_SECRET", secret)
    client = TestClient(create_app(ConnectorRegistry(), StoreAccountService(MemoryAccountRepository())))
    expired = make_jwt(secret, "user-a", expires=time.time() - 10)
    assert client.get("/v1/accounts", headers={"Authorization": f"Bearer {expired}"}).status_code == 401
    valid = make_jwt(secret, "user-a")
    tampered = valid[:-1] + ("a" if valid[-1] != "a" else "b")
    assert client.get("/v1/accounts", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401


class MemoryApprovalRepository:
    def __init__(self):
        self.items = {}

    def propose(self, owner_id, action_type, payload):
        item = {
            "action_id": "approval-1", "owner_id": owner_id,
            "action_type": action_type, "payload": payload, "status": "proposed",
        }
        self.items[item["action_id"]] = item
        return item

    def list_for_owner(self, owner_id, limit=50):
        return [item for item in self.items.values() if item["owner_id"] == owner_id][:limit]

    def get(self, owner_id, action_id):
        item = self.items.get(action_id)
        return item if item and item["owner_id"] == owner_id else None

    def decide(self, owner_id, action_id, *, approve):
        item = self.get(owner_id, action_id)
        if not item or item["status"] != "proposed":
            return False
        item["status"] = "approved" if approve else "rejected"
        return True

    def events_for_owner(self, owner_id, limit=100):
        return [
            {"action_id": item["action_id"], "event_type": item["status"]}
            for item in self.items.values() if item["owner_id"] == owner_id
        ][:limit]


def test_approval_api_is_owner_scoped_and_requires_verified_jwt(monkeypatch):
    secret = "test-signing-secret-at-least-32-bytes"
    monkeypatch.setenv("AI_COMMERCE_JWT_SECRET", secret)
    repository = MemoryApprovalRepository()
    client = TestClient(create_app(ConnectorRegistry(), approval_repository=repository))
    owner_token = make_jwt(secret, "owner-a")
    other_token = make_jwt(secret, "owner-b")

    created = client.post(
        "/v1/approvals",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"action_type": "store.publish", "payload": {"listing_id": "L-1"}},
    )
    assert created.status_code == 201
    assert created.json()["owner_id"] == "owner-a"

    assert client.get(
        "/v1/approvals/approval-1",
        headers={"Authorization": f"Bearer {other_token}"},
    ).status_code == 404
    assert client.post(
        "/v1/approvals/approval-1/decision",
        headers={"Authorization": f"Bearer {other_token}"},
        json={"approve": True},
    ).status_code == 404

    decided = client.post(
        "/v1/approvals/approval-1/decision",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"approve": True},
    )
    assert decided.status_code == 200
    assert decided.json() == {"status": "approved"}
    assert client.get(
        "/v1/approvals",
        headers={"Authorization": f"Bearer {owner_token}"},
    ).json()["approvals"][0]["status"] == "approved"


def test_approval_api_fails_closed_without_storage(monkeypatch):
    secret = "test-signing-secret-at-least-32-bytes"
    monkeypatch.setenv("AI_COMMERCE_JWT_SECRET", secret)
    client = TestClient(create_app(ConnectorRegistry()))
    token = make_jwt(secret, "owner-a")
    response = client.get(
        "/v1/approvals", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 503


def test_approval_event_api_is_owner_scoped_and_validates_limit(monkeypatch):
    secret = "test-signing-secret-at-least-32-bytes"
    monkeypatch.setenv("AI_COMMERCE_JWT_SECRET", secret)
    repository = MemoryApprovalRepository()
    client = TestClient(create_app(ConnectorRegistry(), approval_repository=repository))
    owner = make_jwt(secret, "owner-a")
    other = make_jwt(secret, "owner-b")

    client.post(
        "/v1/approvals",
        headers={"Authorization": f"Bearer {owner}"},
        json={"action_type": "store.publish", "payload": {"sku": "SKU-1"}},
    )
    own = client.get(
        "/v1/approval-events",
        headers={"Authorization": f"Bearer {owner}"},
    )
    foreign = client.get(
        "/v1/approval-events",
        headers={"Authorization": f"Bearer {other}"},
    )
    invalid = client.get(
        "/v1/approval-events?limit=201",
        headers={"Authorization": f"Bearer {owner}"},
    )
    assert own.status_code == 200
    assert own.json()["events"][0]["event_type"] == "proposed"
    assert foreign.json() == {"events": []}
    assert invalid.status_code == 422


class MemoryTaskQueue:
    def __init__(self):
        from types import SimpleNamespace

        from app.queue.store import JobStatus

        self.items = {}
        self._record = SimpleNamespace
        self._status = JobStatus

    def enqueue(self, user_id, task_type, payload):
        item = self._record(
            job_id="job-1", user_id=user_id, task_type=task_type, payload=payload,
            status=self._status.QUEUED, attempts=0, max_attempts=3,
            created_at="2026-12-10T00:00:00Z", updated_at="2026-12-10T00:00:00Z",
            result=None, last_error=None,
        )
        self.items[item.job_id] = item
        return item

    def get(self, job_id):
        return self.items.get(job_id)

    def list_failed_for_owner(self, user_id, limit=100):
        return [
            item for item in self.items.values()
            if item.user_id == user_id and item.status == self._status.FAILED
        ][:limit]

    def retry_failed(self, job_id, user_id):
        item = self.items.get(job_id)
        if (
            item is None
            or item.user_id != user_id
            or item.status != self._status.FAILED
            or item.task_type != "research.prepare"
        ):
            return None
        item.status = self._status.QUEUED
        item.attempts = 0
        item.last_error = None
        item.result = None
        return item

    def cancel(self, job_id, user_id):
        item = self.items.get(job_id)
        if item is None or item.user_id != user_id or item.status != self._status.QUEUED:
            return False
        item.status = self._status.CANCELLED
        return True


def test_jobs_api_enqueues_only_allowlisted_task_and_scopes_status(monkeypatch):
    secret = "test-signing-secret-at-least-32-bytes"
    monkeypatch.setenv("AI_COMMERCE_JWT_SECRET", secret)
    queue = MemoryTaskQueue()
    client = TestClient(create_app(ConnectorRegistry(), task_queue=queue))
    owner = make_jwt(secret, "owner-a")
    other = make_jwt(secret, "owner-b")

    created = client.post(
        "/v1/jobs",
        headers={"Authorization": f"Bearer {owner}"},
        json={"task_type": "research.prepare", "payload": {"query": "market"}},
    )
    assert created.status_code == 202
    assert created.json()["status"] == "queued"
    assert client.get(
        "/v1/jobs/job-1", headers={"Authorization": f"Bearer {other}"}
    ).status_code == 404
    assert client.get(
        "/v1/jobs/job-1", headers={"Authorization": f"Bearer {owner}"}
    ).json()["job_id"] == "job-1"

    forbidden = client.post(
        "/v1/jobs",
        headers={"Authorization": f"Bearer {owner}"},
        json={"task_type": "store.publish", "payload": {}},
    )
    assert forbidden.status_code == 422


def test_jobs_api_cancellation_is_owner_scoped(monkeypatch):
    secret = "test-signing-secret-at-least-32-bytes"
    monkeypatch.setenv("AI_COMMERCE_JWT_SECRET", secret)
    queue = MemoryTaskQueue()
    client = TestClient(create_app(ConnectorRegistry(), task_queue=queue))
    owner = make_jwt(secret, "owner-a")
    other = make_jwt(secret, "owner-b")
    client.post(
        "/v1/jobs",
        headers={"Authorization": f"Bearer {owner}"},
        json={"task_type": "research.prepare", "payload": {"query": "market"}},
    )
    denied = client.post(
        "/v1/jobs/job-1/cancel", headers={"Authorization": f"Bearer {other}"}
    )
    assert denied.status_code == 404
    cancelled = client.post(
        "/v1/jobs/job-1/cancel", headers={"Authorization": f"Bearer {owner}"}
    )
    assert cancelled.status_code == 200
    assert cancelled.json() == {"status": "cancelled"}


def test_failed_jobs_api_is_owner_scoped(monkeypatch):
    secret = "test-signing-secret-at-least-32-bytes"
    monkeypatch.setenv("AI_COMMERCE_JWT_SECRET", secret)
    queue = MemoryTaskQueue()
    client = TestClient(create_app(ConnectorRegistry(), task_queue=queue))
    owner = make_jwt(secret, "owner-a")
    other = make_jwt(secret, "owner-b")
    client.post(
        "/v1/jobs",
        headers={"Authorization": f"Bearer {owner}"},
        json={"task_type": "research.prepare", "payload": {"query": "test"}},
    )
    queue.items["job-1"].status = queue._status.FAILED

    own = client.get("/v1/jobs/failed", headers={"Authorization": f"Bearer {owner}"})
    foreign = client.get("/v1/jobs/failed", headers={"Authorization": f"Bearer {other}"})
    assert own.status_code == 200
    assert own.json()["jobs"][0]["job_id"] == "job-1"
    assert foreign.json() == {"jobs": []}



def test_failed_job_retry_is_owner_scoped_and_only_requeues_research(monkeypatch):
    secret = "test-signing-secret-at-least-32-bytes"
    monkeypatch.setenv("AI_COMMERCE_JWT_SECRET", secret)
    queue = MemoryTaskQueue()
    client = TestClient(create_app(ConnectorRegistry(), task_queue=queue))
    owner = make_jwt(secret, "owner-a")
    other = make_jwt(secret, "owner-b")
    client.post(
        "/v1/jobs",
        headers={"Authorization": f"Bearer {owner}"},
        json={"task_type": "research.prepare", "payload": {"query": "retry"}},
    )
    queue.items["job-1"].status = queue._status.FAILED
    queue.items["job-1"].attempts = 3
    queue.items["job-1"].last_error = "temporary error"

    denied = client.post(
        "/v1/jobs/job-1/retry", headers={"Authorization": f"Bearer {other}"}
    )
    assert denied.status_code == 404
    retried = client.post(
        "/v1/jobs/job-1/retry", headers={"Authorization": f"Bearer {owner}"}
    )
    assert retried.status_code == 202
    assert retried.json()["status"] == "queued"
    assert retried.json()["attempts"] == 0
    assert retried.json()["last_error"] is None
    assert client.post(
        "/v1/jobs/job-1/retry", headers={"Authorization": f"Bearer {owner}"}
    ).status_code == 404


def make_service_jwt(secret, subject, *, issuer="ai-future-os", audience="ai-commerce-os",
                     scope="commerce:accounts:read", expires=None):
    def encode(value):
        raw = json.dumps(value, separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    header = encode({"alg": "HS256", "typ": "JWT"})
    payload = encode({
        "sub": subject,
        "iss": issuer,
        "aud": audience,
        "scope": scope,
        "exp": expires or time.time() + 300,
    })
    signing = f"{header}.{payload}".encode()
    signature = base64.urlsafe_b64encode(
        hmac.new(secret.encode(), signing, hashlib.sha256).digest()
    ).rstrip(b"=").decode()
    return f"{header}.{payload}.{signature}"


def test_service_bridge_returns_only_the_authenticated_tenant_accounts(monkeypatch):
    secret = "service-signing-secret-at-least-32-bytes"
    monkeypatch.setenv("AI_COMMERCE_SERVICE_JWT_SECRET", secret)
    monkeypatch.setenv("AI_COMMERCE_SERVICE_JWT_ISSUER", "ai-future-os")
    monkeypatch.setenv("AI_COMMERCE_SERVICE_JWT_AUDIENCE", "ai-commerce-os")
    service = StoreAccountService(MemoryAccountRepository())
    service.create(
        account_id="tenant-a-account", owner_id="tenant-a", platform="shopify",
        external_account_id="shop-a",
    )
    service.create(
        account_id="tenant-b-account", owner_id="tenant-b", platform="etsy",
        external_account_id="shop-b",
    )
    client = TestClient(create_app(ConnectorRegistry(), service))
    token = make_service_jwt(secret, "tenant-a")

    response = client.get(
        "/v1/integration/accounts",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert [item["id"] for item in response.json()["accounts"]] == ["tenant-a-account"]


def test_service_bridge_rejects_wrong_issuer_audience_or_scope(monkeypatch):
    secret = "service-signing-secret-at-least-32-bytes"
    monkeypatch.setenv("AI_COMMERCE_SERVICE_JWT_SECRET", secret)
    monkeypatch.setenv("AI_COMMERCE_SERVICE_JWT_ISSUER", "ai-future-os")
    monkeypatch.setenv("AI_COMMERCE_SERVICE_JWT_AUDIENCE", "ai-commerce-os")
    client = TestClient(create_app(ConnectorRegistry()))

    tokens = [
        make_service_jwt(secret, "tenant-a", issuer="untrusted"),
        make_service_jwt(secret, "tenant-a", audience="another-api"),
        make_service_jwt(secret, "tenant-a", scope="commerce:orders:write"),
    ]
    for token in tokens:
        response = client.get(
            "/v1/integration/connectors",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 401


def test_service_bridge_fails_closed_when_configuration_is_missing(monkeypatch):
    monkeypatch.delenv("AI_COMMERCE_SERVICE_JWT_SECRET", raising=False)
    monkeypatch.delenv("AI_COMMERCE_SERVICE_JWT_ISSUER", raising=False)
    monkeypatch.delenv("AI_COMMERCE_SERVICE_JWT_AUDIENCE", raising=False)
    client = TestClient(create_app(ConnectorRegistry()))
    response = client.get(
        "/v1/integration/connectors",
        headers={"Authorization": "Bearer arbitrary"},
    )
    assert response.status_code == 503



def test_service_bridge_exposes_shopify_inventory_without_live_credentials(monkeypatch):
    from app.connectors.bootstrap import build_connector_registry

    secret = "service-signing-secret-at-least-32-bytes"
    monkeypatch.setenv("AI_COMMERCE_SERVICE_JWT_SECRET", secret)
    monkeypatch.setenv("AI_COMMERCE_SERVICE_JWT_ISSUER", "ai-future-os")
    monkeypatch.setenv("AI_COMMERCE_SERVICE_JWT_AUDIENCE", "ai-commerce-os")
    for name in (
        "SHOPIFY_SHOP_DOMAIN",
        "SHOPIFY_ACCESS_TOKEN",
        "SHOPIFY_SCOPES",
        "SHOPIFY_API_VERSION",
    ):
        monkeypatch.delenv(name, raising=False)

    client = TestClient(create_app(build_connector_registry()))
    token = make_service_jwt(secret, "tenant-a")

    response = client.get(
        "/v1/integration/connectors",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "connectors": {"shopify": {"status": "not_configured"}}
    }
