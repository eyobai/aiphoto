"""Buying credits end to end against a fake Chapa (HTTP level): checkout, verify, webhooks, review, sweep."""

import hashlib
import hmac
import json
import threading
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.main import create_app
from app.models import CreditKind, CreditLedgerEntry, Payment, PaymentEvent, User
from app.payments import registry
from app.payments.chapa import ChapaProvider
from app.payments.telebirr import TelebirrProvider
from app.services import payments as svc

pytestmark = pytest.mark.db
ADMIN = {"X-Admin-Token": "test-admin-token"}
WEBHOOK_SECRET = "whsec-test-123456"


class FakeChapa:
    """Chapa's API as far as we use it. `outcome[tx_ref]` is what verify will report."""

    def __init__(self) -> None:
        self.opened: dict[str, dict] = {}
        self.outcome: dict[str, dict] = {}

    def pay(self, tx_ref: str, **override) -> None:
        o = self.opened[tx_ref]
        self.outcome[tx_ref] = {"status": "success", "tx_ref": tx_ref, "amount": o["amount"], "currency": o["currency"],
                                "mode": "test", "reference": f"AP{tx_ref[-6:]}", **override}  # fmt: skip

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer CHASECK_TEST-key"
        if request.method == "POST" and request.url.path == "/v1/transaction/initialize":
            body = json.loads(request.content)
            self.opened[body["tx_ref"]] = body
            return httpx.Response(
                200,
                json={
                    "status": "success",
                    "data": {"checkout_url": f"https://checkout.chapa.co/{body['tx_ref']}"},
                },
            )
        if request.method == "GET" and request.url.path.startswith("/v1/transaction/verify/"):
            ref = request.url.path.rsplit("/", 1)[1]
            if ref in self.outcome:
                return httpx.Response(200, json={"status": "success", "data": self.outcome[ref]})
            if ref in self.opened:
                return httpx.Response(
                    200, json={"status": "success", "data": {"status": "pending", "tx_ref": ref}}
                )
            return httpx.Response(404, json={"message": "Invalid transaction or Transaction not found"})
        return httpx.Response(404)


@pytest.fixture
def chapa(monkeypatch) -> FakeChapa:
    fake = FakeChapa()
    provs = {"chapa": ChapaProvider("CHASECK_TEST-key", "https://api.chapa.co", transport=httpx.MockTransport(fake.handler)),
             "telebirr": TelebirrProvider()}  # fmt: skip
    monkeypatch.setattr(registry, "providers", lambda: provs)
    monkeypatch.setattr("app.api.v1.payments.providers", lambda: provs)
    s = get_settings()
    monkeypatch.setattr(s, "chapa_webhook_secret", type(s.chapa_webhook_secret)(WEBHOOK_SECRET))
    monkeypatch.setattr(s, "web_app_url", "https://photo.example.com")
    monkeypatch.setattr(s, "public_api_url", "https://api.example.com")
    return fake


@pytest.fixture
def client(db, chapa) -> TestClient:
    with get_session_factory()() as s:
        svc.seed_packages(s)
        s.commit()
    return TestClient(create_app())


def register(client: TestClient) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {client.post('/api/v1/devices', json={'platform': 'web'}).json()['token']}"
    }


def buy(client: TestClient, auth: dict, package: str = "starter", key: str | None = None) -> dict:
    r = client.post("/api/v1/payments/checkout", headers=auth | {"Idempotency-Key": key or str(uuid.uuid4())},
                    json={"package": package, "provider": "chapa"})  # fmt: skip
    assert r.status_code == 201, r.text
    return r.json()


def credits_of(client: TestClient, auth: dict) -> int:
    return client.get("/api/v1/me", headers=auth).json()["credits"]


def test_packages_and_providers_are_listed(client: TestClient) -> None:
    body = client.get("/api/v1/credit-packages").json()
    assert [p["code"] for p in body["packages"]] == ["starter", "shop", "pro_month"]
    assert body["packages"][0] == {"code": "starter", "name": {"en": "Starter", "am": "መነሻ"}, "credits": 10,
                                   "pro_days": 0, "price_minor": 15000, "currency": "ETB"}  # fmt: skip
    assert {(p["name"], p["available"], p["test_mode"]) for p in body["providers"]} == {
        ("chapa", True, True),
        ("telebirr", False, False),
    }


def test_checkout_opens_a_chapa_payment(client: TestClient, chapa: FakeChapa) -> None:
    auth = register(client)
    p = buy(client, auth)
    assert p["status"] == "pending" and p["checkout_url"] == f"https://checkout.chapa.co/{p['tx_ref']}"
    sent = chapa.opened[p["tx_ref"]]
    assert (sent["amount"], sent["currency"]) == ("150.00", "ETB")
    assert sent["return_url"] == f"https://photo.example.com/payments/return?tx_ref={p['tx_ref']}"
    assert sent["callback_url"] == "https://api.example.com/api/v1/payments/chapa/callback"


def test_paid_payment_adds_credits_exactly_once(client: TestClient, chapa: FakeChapa) -> None:
    auth = register(client)
    p = buy(client, auth)
    assert client.get(f"/api/v1/payments/{p['tx_ref']}", headers=auth).json()["status"] == "pending"
    assert credits_of(client, auth) == 3

    chapa.pay(p["tx_ref"])
    with get_session_factory()() as s:
        s.execute(Payment.__table__.update().values(last_checked_at=None))  # skip the 5 s re-check pause
        s.commit()
    paid = client.get(f"/api/v1/payments/{p['tx_ref']}", headers=auth).json()
    assert paid["status"] == "paid" and paid["paid_at"] and paid["checkout_url"] is None
    # Callback, webhook and a second look: still credited once.
    client.get("/api/v1/payments/chapa/callback", params={"trx_ref": p["tx_ref"], "status": "success"})
    client.get(f"/api/v1/payments/{p['tx_ref']}", headers=auth)
    assert credits_of(client, auth) == 13
    entries = client.get("/api/v1/credits", headers=auth).json()["entries"]
    assert [(e["kind"], e["delta"], e["reason"]) for e in entries][0] == ("topup", 10, "purchase:starter")


def test_same_idempotency_key_returns_the_same_payment(client: TestClient, chapa: FakeChapa) -> None:
    auth = register(client)
    a, b = buy(client, auth, key="k1"), buy(client, auth, key="k1")
    assert a["tx_ref"] == b["tx_ref"] and len(chapa.opened) == 1


def test_unknown_package_and_unavailable_provider(client: TestClient) -> None:
    auth = register(client)
    k = {"Idempotency-Key": "x"}
    assert (
        client.post("/api/v1/payments/checkout", headers=auth | k, json={"package": "nope"}).status_code
        == 404
    )
    r = client.post(
        "/api/v1/payments/checkout",
        headers=auth | {"Idempotency-Key": "y"},
        json={"package": "starter", "provider": "telebirr"},
    )
    assert r.status_code == 409 and r.json()["detail"]["code"] == "provider_unavailable"


def test_pro_package_removes_the_watermark_and_stacks(client: TestClient, chapa: FakeChapa) -> None:
    auth = register(client)
    for _ in range(2):
        p = buy(client, auth, "pro_month")
        chapa.pay(p["tx_ref"])
        client.get("/api/v1/payments/chapa/callback", params={"trx_ref": p["tx_ref"]})
    me = client.get("/api/v1/me", headers=auth).json()
    assert me["has_pro"] is True and me["plan"] == "pro" and me["credits"] == 3 + 60 * 2
    with get_session_factory()() as s:
        user = s.scalar(select(User).where(User.plan == "pro"))
        assert user.plan_expires_at > datetime.now(UTC) + timedelta(days=59)  # two months, not one


def sign(body: bytes) -> str:
    return hmac.new(WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()


def test_signed_webhook_credits_after_verifying(client: TestClient, chapa: FakeChapa) -> None:
    auth = register(client)
    p = buy(client, auth)
    chapa.pay(p["tx_ref"])
    body = json.dumps({"tx_ref": p["tx_ref"], "status": "success", "amount": "150.00"}).encode()
    r = client.post(
        "/api/v1/payments/chapa/webhook",
        content=body,
        headers={"x-chapa-signature": sign(body), "content-type": "application/json"},
    )
    assert r.status_code == 200
    assert credits_of(client, auth) == 13


def test_unsigned_or_lying_webhooks_credit_nothing(client: TestClient, chapa: FakeChapa) -> None:
    auth = register(client)
    p = buy(client, auth)
    body = json.dumps({"tx_ref": p["tx_ref"], "status": "success"}).encode()
    bad = client.post(
        "/api/v1/payments/chapa/webhook", content=body, headers={"x-chapa-signature": "00" * 32}
    )
    assert bad.status_code == 401
    # Correctly signed but Chapa itself says not paid: still nothing.
    ok = client.post(
        "/api/v1/payments/chapa/webhook", content=body, headers={"x-chapa-signature": sign(body)}
    )
    assert ok.status_code == 200 and credits_of(client, auth) == 3
    with get_session_factory()() as s:
        assert [e.signature_valid for e in s.scalars(select(PaymentEvent).order_by(PaymentEvent.id))] == [
            False,
            True,
        ]


def test_wrong_amount_goes_to_review_never_credited(client: TestClient, chapa: FakeChapa) -> None:
    auth = register(client)
    p = buy(client, auth)
    chapa.pay(p["tx_ref"], amount="15.00")
    client.get("/api/v1/payments/chapa/callback", params={"trx_ref": p["tx_ref"]})
    assert client.get(f"/api/v1/payments/{p['tx_ref']}", headers=auth).json()["status"] == "review"
    assert credits_of(client, auth) == 3
    review = client.get("/api/v1/admin/payments?status=review", headers=ADMIN).json()
    assert [(r["tx_ref"], "amount" in r["reason"]) for r in review] == [(p["tx_ref"], True)]
    assert client.get("/api/v1/admin/payments", headers={"X-Admin-Token": "nope"}).status_code == 403


def test_failed_payment(client: TestClient, chapa: FakeChapa) -> None:
    auth = register(client)
    p = buy(client, auth)
    chapa.outcome[p["tx_ref"]] = {"status": "failed/cancelled", "tx_ref": p["tx_ref"]}
    client.get("/api/v1/payments/chapa/callback", params={"trx_ref": p["tx_ref"]})
    assert client.get(f"/api/v1/payments/{p['tx_ref']}", headers=auth).json()["status"] == "failed"


def test_sweep_confirms_abandoned_payments_and_expires_old_ones(client: TestClient, chapa: FakeChapa) -> None:
    auth = register(client)
    paid, old = buy(client, auth), buy(client, auth)
    chapa.pay(paid["tx_ref"])
    with get_session_factory()() as s:
        s.execute(
            Payment.__table__.update()
            .where(Payment.tx_ref == paid["tx_ref"])
            .values(created_at=datetime.now(UTC) - timedelta(minutes=5))
        )
        s.execute(
            Payment.__table__.update()
            .where(Payment.tx_ref == old["tx_ref"])
            .values(created_at=datetime.now(UTC) - timedelta(days=2))
        )
        s.commit()
        assert svc.sweep(s) == {"paid": 1, "expired": 1}
    assert credits_of(client, auth) == 13


def test_concurrent_confirmations_credit_once(client: TestClient, chapa: FakeChapa) -> None:
    auth = register(client)
    p = buy(client, auth)
    chapa.pay(p["tx_ref"])
    barrier = threading.Barrier(6)

    def confirm() -> None:
        with get_session_factory()() as s:
            barrier.wait()
            svc.refresh(s, p["tx_ref"], force=True)

    threads = [threading.Thread(target=confirm) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    with get_session_factory()() as s:
        topups = s.scalars(select(CreditLedgerEntry).where(CreditLedgerEntry.kind == CreditKind.TOPUP)).all()
    assert len(topups) == 1 and credits_of(client, auth) == 13


def test_price_change_does_not_change_an_opened_payment(client: TestClient, chapa: FakeChapa) -> None:
    auth = register(client)
    p = buy(client, auth)
    r = client.put("/api/v1/admin/credit-packages/starter", headers=ADMIN,
                   json={"name": {"en": "Starter", "am": "መነሻ"}, "credits": 12, "price_minor": 20000})  # fmt: skip
    assert r.status_code == 200 and r.json()["price_minor"] == 20000
    chapa.pay(p["tx_ref"])  # paid 150.00 as opened
    client.get("/api/v1/payments/chapa/callback", params={"trx_ref": p["tx_ref"]})
    assert credits_of(client, auth) == 13  # the 10 credits it was opened with
    assert client.get("/api/v1/credit-packages").json()["packages"][0]["price_minor"] == 20000
    assert (
        client.put(
            "/api/v1/admin/credit-packages/x", json={"name": {"en": "X"}, "credits": 1, "price_minor": 100}
        ).status_code
        == 403
    )


def test_payments_are_private(client: TestClient, chapa: FakeChapa) -> None:
    alice, bob = register(client), register(client)
    p = buy(client, alice)
    assert client.get(f"/api/v1/payments/{p['tx_ref']}", headers=bob).status_code == 404
    assert [x["tx_ref"] for x in client.get("/api/v1/payments", headers=alice).json()] == [p["tx_ref"]]
    assert client.get("/api/v1/payments", headers=bob).json() == []


def test_a_payment_chapa_refused_to_open_stays_refused_on_retry(
    client: TestClient, chapa: FakeChapa, monkeypatch
) -> None:
    auth = register(client)
    provs = registry.providers()
    monkeypatch.setitem(provs, "chapa", ChapaProvider("CHASECK_TEST-key", "https://api.chapa.co",
                                                       transport=httpx.MockTransport(lambda r: httpx.Response(400, json={"message": "bad"}))))  # fmt: skip
    for _ in range(2):
        r = client.post(
            "/api/v1/payments/checkout",
            headers=auth | {"Idempotency-Key": "same"},
            json={"package": "starter"},
        )
        assert r.status_code == 503 and r.json()["detail"]["code"] == "provider_error"


def test_checkout_url_must_be_https_from_real_chapa() -> None:
    fake = httpx.MockTransport(
        lambda r: httpx.Response(200, json={"data": {"checkout_url": "http://evil.example/pay"}})
    )
    req = svc.CheckoutRequest(tx_ref="t", amount_minor=100, currency="ETB", title="x", description="y",
                              return_url="https://a", callback_url="https://b")  # fmt: skip
    with pytest.raises(svc.PaymentError):
        ChapaProvider("CHASECK_TEST-key", "https://api.chapa.co", transport=fake).start(req)
    local = ChapaProvider("CHASECK_TEST-key", "http://127.0.0.1:8765", transport=fake)
    assert local.start(req) == "http://evil.example/pay"
