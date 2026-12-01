"""Video API end to end with mock providers (Celery eager): director, render job, credits, refunds."""

import io
import uuid
from unittest.mock import patch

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
    return {
        "Authorization": f"Bearer {client.post('/api/v1/devices', json={'platform': 'web'}).json()['token']}"
    }


def key() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid.uuid4())}


def upload(client: TestClient, auth: dict, color=(30, 90, 200)) -> str:
    img = Image.new("RGB", (300, 400), (235, 235, 232))
    img.paste(color, (110, 60, 190, 360))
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


def brief(**kw) -> dict:
    return {"product": "የቆዳ ቦርሳ", "price": "2500", "language": "am", "duration": 5, "photo_count": 2, **kw}


def test_director_returns_three_editable_angles(client: TestClient) -> None:
    auth = register(client)
    client.put("/api/v1/brand-kit", headers=auth, json={"colors": ["#D62828"]})
    r = client.post("/api/v1/videos/director", headers=auth, json=brief())
    assert r.status_code == 200, r.text
    body = r.json()
    assert [a["key"] for a in body["angles"]] == ["showcase", "offer", "story"]
    assert body["source"] == "rules"  # the mock LLM answers with no angles -> built-in rules
    sb = body["angles"][0]["storyboard"]
    assert sb["accent"] == "#D62828"  # brand colour by default
    assert sb["end_card"]["price"] == "2,500 ብር"


def test_video_with_ai_scene_and_voice_costs_two_credits(client: TestClient) -> None:
    auth = register(client)
    assets = [upload(client, auth), upload(client, auth, (200, 40, 40))]
    sb = client.post("/api/v1/videos/director", headers=auth, json=brief()).json()["angles"][1]["storyboard"]
    assert sb["background"]["type"] == "scene" and sb["voiceover"]
    r = client.post("/api/v1/videos", headers=auth | key(), json={"asset_ids": assets, "storyboard": sb})
    assert r.status_code == 202, r.text
    video = client.get(f"/api/v1/videos/{r.json()['job_id']}", headers=auth).json()
    assert (video["status"], video["progress"], video["credits_needed"]) == ("succeeded", 100, 2)
    assert video["result"]["credits_spent"] == 2
    mp4 = httpx.get(video["video_url"]).content
    assert mp4[4:8] == b"ftyp" and len(mp4) > 10_000
    assert Image.open(io.BytesIO(httpx.get(video["poster_url"]).content)).size == (720, 1280)
    assert client.get("/api/v1/me", headers=auth).json()["credits"] == 1


def test_gradient_video_without_voice_is_free(client: TestClient) -> None:
    auth = register(client)
    asset = upload(client, auth)
    sb = client.post(
        "/api/v1/videos/director",
        headers=auth,
        json=brief(photo_count=1, use_ai_background=False, voiceover=False),
    ).json()["angles"][0]["storyboard"]
    r = client.post("/api/v1/videos", headers=auth | key(), json={"asset_ids": [asset], "storyboard": sb})
    assert client.get(f"/api/v1/videos/{r.json()['job_id']}", headers=auth).json()["status"] == "succeeded"
    assert client.get("/api/v1/me", headers=auth).json()["credits"] == 3


def test_failed_render_refunds_the_scene_and_voice(client: TestClient) -> None:
    auth = register(client)
    asset = upload(client, auth)
    sb = client.post("/api/v1/videos/director", headers=auth, json=brief(photo_count=1)).json()["angles"][0][
        "storyboard"
    ]
    with patch("app.video.render.VideoRenderer.render", side_effect=RuntimeError("ffmpeg died")):
        r = client.post("/api/v1/videos", headers=auth | key(), json={"asset_ids": [asset], "storyboard": sb})
    video = client.get(f"/api/v1/videos/{r.json()['job_id']}", headers=auth).json()
    assert (video["status"], video["error"]) == ("failed", "internal_error")
    assert client.get("/api/v1/me", headers=auth).json()["credits"] == 3
    kinds = [e["kind"] for e in client.get("/api/v1/credits", headers=auth).json()["entries"]]
    assert kinds.count("refund") == 2


def test_not_enough_credits_is_refused_up_front(client: TestClient) -> None:
    auth = register(client)
    for seed in (1, 2):  # 3 -> 1 (different seeds: an identical scene would come from the cache for free)
        client.post("/api/v1/scenes", headers=auth | key(), json={"preset": "marble", "seed": seed})
    asset = upload(client, auth)
    sb = client.post("/api/v1/videos/director", headers=auth, json=brief(photo_count=1)).json()["angles"][0][
        "storyboard"
    ]
    r = client.post("/api/v1/videos", headers=auth | key(), json={"asset_ids": [asset], "storyboard": sb})
    assert r.status_code == 402 and r.json()["detail"]["required"] == 2


def test_validation_ownership_and_idempotency(client: TestClient) -> None:
    alice, bob = register(client), register(client)
    a = upload(client, alice)
    sb = client.post(
        "/api/v1/videos/director",
        headers=alice,
        json=brief(photo_count=1, use_ai_background=False, voiceover=False),
    ).json()["angles"][0]["storyboard"]
    assert (
        client.post(
            "/api/v1/videos", headers=bob | key(), json={"asset_ids": [a], "storyboard": sb}
        ).status_code
        == 404
    )
    two_photo = {**sb, "shots": [{**sb["shots"][0], "photo": 1}]}
    assert (
        client.post(
            "/api/v1/videos", headers=alice | key(), json={"asset_ids": [a], "storyboard": two_photo}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/videos", headers=alice | key(), json={"asset_ids": [a] * 2, "storyboard": sb}
        ).status_code
        == 422
    )
    k = key()
    first = client.post("/api/v1/videos", headers=alice | k, json={"asset_ids": [a], "storyboard": sb})
    again = client.post("/api/v1/videos", headers=alice | k, json={"asset_ids": [a], "storyboard": sb})
    assert (first.status_code, again.status_code) == (202, 200) and first.json()["job_id"] == again.json()[
        "job_id"
    ]
    assert client.get(f"/api/v1/videos/{first.json()['job_id']}", headers=bob).status_code == 404
