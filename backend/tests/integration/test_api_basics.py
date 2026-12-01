"""API tests: device sign-up, credits and the upload flow (S3 = MinIO or an S3 emulator)."""

import io

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.core import storage
from app.main import create_app

pytestmark = pytest.mark.db


@pytest.fixture
def client(db) -> TestClient:
    storage.ensure_bucket()
    return TestClient(create_app())


def register(client: TestClient) -> dict[str, str]:
    r = client.post("/api/v1/devices", json={"platform": "android", "app_version": "0.1.0", "locale": "am"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def jpeg_bytes(w: int = 64, h: int = 48) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (200, 30, 30)).save(buf, "JPEG")
    return buf.getvalue()


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}
    r = client.get("/health/ready")
    assert r.status_code == 200, r.json()


def test_new_device_gets_token_and_starter_credits(client: TestClient) -> None:
    auth = register(client)
    me = client.get("/api/v1/me", headers=auth).json()
    assert me["credits"] == 3
    assert me["plan"] == "free" and me["has_pro"] is False

    ledger = client.get("/api/v1/credits", headers=auth).json()
    assert ledger["balance"] == 3
    assert [(e["kind"], e["delta"], e["reason"]) for e in ledger["entries"]] == [("grant", 3, "starter")]


@pytest.mark.parametrize("header", [None, "Bearer nope", "Bearer dev_unknown", "Basic abc"])
def test_requests_without_a_valid_token_are_refused(client: TestClient, header: str | None) -> None:
    headers = {"Authorization": header} if header else {}
    assert client.get("/api/v1/me", headers=headers).status_code == 401


def test_device_registration_is_rate_limited_per_ip(client: TestClient, monkeypatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "device_registrations_per_ip_per_hour", 2)
    codes = [client.post("/api/v1/devices", json={"platform": "android"}).status_code for _ in range(3)]
    assert codes == [201, 201, 429]


def test_upload_flow(client: TestClient) -> None:
    auth = register(client)
    data = jpeg_bytes()
    r = client.post(
        "/api/v1/uploads",
        headers=auth,
        json={"kind": "original", "content_type": "image/jpeg", "size_bytes": len(data)},
    )
    assert r.status_code == 201, r.text
    up = r.json()

    # Completing before the bytes arrive is a clear, retryable error.
    assert client.post(f"/api/v1/uploads/{up['asset_id']}/complete", headers=auth).status_code == 409

    put = httpx.put(up["upload_url"], content=data, headers=up["headers"])
    assert put.status_code == 200, put.text

    done = client.post(f"/api/v1/uploads/{up['asset_id']}/complete", headers=auth)
    assert done.status_code == 200, done.text
    body = done.json()
    assert (body["status"], body["width"], body["height"]) == ("ready", 64, 48)
    assert body["url"]

    # Completing twice is harmless.
    assert client.post(f"/api/v1/uploads/{up['asset_id']}/complete", headers=auth).json()["status"] == "ready"


def test_upload_that_is_not_an_image_is_rejected(client: TestClient) -> None:
    auth = register(client)
    up = client.post(
        "/api/v1/uploads",
        headers=auth,
        json={"kind": "original", "content_type": "image/jpeg", "size_bytes": 10},
    ).json()
    httpx.put(up["upload_url"], content=b"not a jpeg", headers=up["headers"])
    assert client.post(f"/api/v1/uploads/{up['asset_id']}/complete", headers=auth).status_code == 422


def test_users_cannot_see_each_others_assets(client: TestClient) -> None:
    alice, bob = register(client), register(client)
    up = client.post(
        "/api/v1/uploads",
        headers=alice,
        json={"kind": "original", "content_type": "image/png", "size_bytes": 10},
    ).json()
    assert client.get(f"/api/v1/assets/{up['asset_id']}", headers=bob).status_code == 404
    assert client.post(f"/api/v1/uploads/{up['asset_id']}/complete", headers=bob).status_code == 404


def test_upload_size_is_limited(client: TestClient) -> None:
    auth = register(client)
    r = client.post(
        "/api/v1/uploads",
        headers=auth,
        json={"kind": "original", "content_type": "image/jpeg", "size_bytes": 9 * 1024 * 1024},
    )
    assert r.status_code == 422


def test_web_app_origin_passes_cors_and_registers_as_web(client: TestClient) -> None:
    pre = client.options(
        "/api/v1/me",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,idempotency-key,content-type",
        },
    )
    assert pre.status_code == 200
    assert pre.headers["access-control-allow-origin"] == "http://localhost:5173"
    other = client.options(
        "/api/v1/me", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"}
    )
    assert "access-control-allow-origin" not in other.headers
    assert client.post("/api/v1/devices", json={"platform": "web"}).status_code == 201
