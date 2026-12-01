"""AI endpoints end to end with mock providers (Celery runs tasks eagerly in tests)."""

import io
import uuid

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
    r = client.post("/api/v1/devices", json={"platform": "android"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def key() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid.uuid4())}


def test_presets_are_bilingual(client: TestClient) -> None:
    presets = client.get("/api/v1/scene-presets").json()
    assert len(presets) >= 10
    assert all(p["name"]["en"] and p["name"]["am"] for p in presets)


def test_scene_job_runs_and_charges_one_credit(client: TestClient) -> None:
    auth = register(client)
    r = client.post(
        "/api/v1/scenes", headers=auth | key(), json={"preset": "marble", "aspect_ratio": "4:5", "seed": 1}
    )
    assert r.status_code == 202, r.text
    job = client.get(f"/api/v1/jobs/{r.json()['job_id']}", headers=auth).json()

    assert job["status"] == "succeeded", job
    result = job["result"]
    assert result["credits_spent"] == 1 and result["cache_hit"] is False
    assert abs(result["width"] / result["height"] - 0.8) < 0.01
    img = Image.open(io.BytesIO(httpx.get(result["url"]).content))
    assert img.size == (result["width"], result["height"])
    assert client.get("/api/v1/me", headers=auth).json()["credits"] == 2


def test_same_idempotency_key_returns_the_same_job(client: TestClient) -> None:
    auth = register(client)
    k = key()
    a = client.post("/api/v1/scenes", headers=auth | k, json={"prompt": "on a wooden table", "seed": 5})
    b = client.post("/api/v1/scenes", headers=auth | k, json={"prompt": "on a wooden table", "seed": 5})
    assert (a.status_code, b.status_code) == (202, 200)
    assert a.json()["job_id"] == b.json()["job_id"]
    assert client.get("/api/v1/me", headers=auth).json()["credits"] == 2


def test_no_credits_is_402_and_creates_no_job(client: TestClient) -> None:
    auth = register(client)
    for i in range(3):
        client.post("/api/v1/scenes", headers=auth | key(), json={"preset": "marble", "seed": i})
    r = client.post("/api/v1/scenes", headers=auth | key(), json={"preset": "marble", "seed": 99})
    assert r.status_code == 402
    assert r.json()["detail"]["code"] == "insufficient_credits"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"prompt": "   "},
        {"preset": "does-not-exist"},
        {"prompt": "x" * 301},
        {"preset": "marble", "aspect_ratio": "7:3"},
    ],
)
def test_bad_scene_requests(client: TestClient, body: dict) -> None:
    assert client.post("/api/v1/scenes", headers=register(client) | key(), json=body).status_code == 422


def test_idempotency_key_is_required(client: TestClient) -> None:
    assert (
        client.post("/api/v1/scenes", headers=register(client), json={"preset": "marble"}).status_code == 400
    )


def test_amharic_prompt_is_accepted(client: TestClient) -> None:
    auth = register(client)
    r = client.post("/api/v1/scenes", headers=auth | key(), json={"prompt": "በእንጨት ጠረጴዛ ላይ፣ ለስላሳ ብርሃን"})
    assert r.status_code == 202
    assert client.get(f"/api/v1/jobs/{r.json()['job_id']}", headers=auth).json()["status"] == "succeeded"


def upload_photo(client: TestClient, auth: dict[str, str]) -> str:
    img = Image.new("RGB", (120, 90), (240, 240, 240))
    img.paste((10, 120, 10), (30, 20, 90, 70))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=95)
    data = buf.getvalue()
    up = client.post(
        "/api/v1/uploads",
        headers=auth,
        json={"kind": "original", "content_type": "image/jpeg", "size_bytes": len(data)},
    ).json()
    httpx.put(up["upload_url"], content=data, headers=up["headers"])
    client.post(f"/api/v1/uploads/{up['asset_id']}/complete", headers=auth)
    return up["asset_id"]


def test_server_cutout_is_free(client: TestClient) -> None:
    auth = register(client)
    asset_id = upload_photo(client, auth)
    r = client.post("/api/v1/cutouts", headers=auth | key(), json={"asset_id": asset_id})
    assert r.status_code == 202, r.text
    job = client.get(f"/api/v1/jobs/{r.json()['job_id']}", headers=auth).json()
    assert job["status"] == "succeeded", job
    cut = Image.open(io.BytesIO(httpx.get(job["result"]["url"]).content))
    assert cut.mode == "RGBA" and cut.size == (120, 90)
    assert client.get("/api/v1/me", headers=auth).json()["credits"] == 3


def test_jobs_are_private(client: TestClient) -> None:
    alice, bob = register(client), register(client)
    job_id = client.post("/api/v1/scenes", headers=alice | key(), json={"preset": "marble"}).json()["job_id"]
    assert client.get(f"/api/v1/jobs/{job_id}", headers=bob).status_code == 404


def test_cutout_of_someone_elses_asset_is_refused(client: TestClient) -> None:
    alice, bob = register(client), register(client)
    asset_id = upload_photo(client, alice)
    assert client.post("/api/v1/cutouts", headers=bob | key(), json={"asset_id": asset_id}).status_code == 404
