"""Templates, brand kit and batch mode through the API (mock AI providers, Celery eager)."""

import io
import uuid
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.core import storage
from app.main import create_app
from app.services.templates import load_seed_files

pytestmark = pytest.mark.db
ADMIN = {"X-Admin-Token": "test-admin-token"}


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


def upload(
    client: TestClient, auth: dict, img: Image.Image, kind: str = "original", fmt: str = "JPEG"
) -> str:
    buf = io.BytesIO()
    img.save(buf, fmt)
    data = buf.getvalue()
    ctype = "image/jpeg" if fmt == "JPEG" else "image/png"
    up = client.post(
        "/api/v1/uploads", headers=auth, json={"kind": kind, "content_type": ctype, "size_bytes": len(data)}
    ).json()
    assert httpx.put(up["upload_url"], content=data, headers=up["headers"]).status_code == 200
    assert client.post(f"/api/v1/uploads/{up['asset_id']}/complete", headers=auth).status_code == 200
    return up["asset_id"]


def product_photo(color=(30, 90, 200)) -> Image.Image:
    img = Image.new("RGB", (300, 400), (235, 235, 232))
    img.paste(color, (110, 60, 190, 360))
    return img


def seed_templates(client: TestClient) -> None:
    for t in load_seed_files():
        r = client.put(f"/api/v1/admin/templates/{t.slug}", headers=ADMIN, json=t.model_dump(mode="json"))
        assert r.status_code == 200, r.text


# ---------------------------------------------------------------------------- templates


def test_templates_list_and_sync_by_revision(client: TestClient) -> None:
    seed_templates(client)
    first = client.get("/api/v1/templates").json()
    assert len(first["templates"]) == 10
    assert [t["slug"] for t in first["templates"]][:2] == ["new-stock", "new-arrival-dark"]  # sort order
    rev = first["revision"]
    assert client.get(f"/api/v1/templates?since_revision={rev}").json()["templates"] == []

    # Change one and retire one: a client syncing from `rev` sees exactly those two.
    sale = next(t for t in load_seed_files() if t.slug == "sale").model_dump(mode="json")
    sale["name"]["en"] = "Big sale"
    assert client.put("/api/v1/admin/templates/sale", headers=ADMIN, json=sale).status_code == 200
    assert client.delete("/api/v1/admin/templates/genna", headers=ADMIN).status_code == 204
    changed = client.get(f"/api/v1/templates?since_revision={rev}").json()["templates"]
    assert {(t["slug"], t["active"]) for t in changed} == {("sale", True), ("genna", False)}
    assert client.get("/api/v1/templates/genna").status_code == 404
    assert len(client.get("/api/v1/templates").json()["templates"]) == 9


def test_template_admin_needs_the_token_and_valid_json(client: TestClient) -> None:
    t = load_seed_files()[0].model_dump(mode="json")
    assert client.put(f"/api/v1/admin/templates/{t['slug']}", json=t).status_code == 403
    assert (
        client.put(
            f"/api/v1/admin/templates/{t['slug']}", headers={"X-Admin-Token": "nope"}, json=t
        ).status_code
        == 403
    )
    bad = {**t, "document": {**t["document"], "background": {"type": "solid", "colors": ["pink"]}}}
    assert client.put(f"/api/v1/admin/templates/{t['slug']}", headers=ADMIN, json=bad).status_code == 422
    assert client.put("/api/v1/admin/templates/other", headers=ADMIN, json=t).status_code == 422


# ----------------------------------------------------------------------------- brand kit


def test_brand_kit_round_trip_with_logo(client: TestClient) -> None:
    auth = register(client)
    empty = client.get("/api/v1/brand-kit", headers=auth).json()
    assert (empty["shop_name"], empty["logo"], empty["auto_apply"]) == (None, None, True)

    logo = upload(client, auth, Image.new("RGBA", (120, 80), (200, 0, 0, 255)), kind="logo", fmt="PNG")
    body = {"shop_name": " Abeba Shop ", "telegram_handle": "abebashop", "phone": "0911 234 567",
            "colors": ["#0e7c5a", "#F7B801"], "logo_asset_id": logo, "auto_apply": True}  # fmt: skip
    r = client.put("/api/v1/brand-kit", headers=auth, json=body)
    assert r.status_code == 200, r.text
    kit = r.json()
    assert (kit["shop_name"], kit["telegram_handle"], kit["colors"]) == (
        "Abeba Shop",
        "@abebashop",
        ["#0E7C5A", "#F7B801"],
    )
    assert kit["logo"]["asset_id"] == logo and kit["logo"]["url"]
    assert client.get("/api/v1/brand-kit", headers=auth).json()["telegram_handle"] == "@abebashop"


@pytest.mark.parametrize(
    "body",
    [
        {"telegram_handle": "a b"},
        {"phone": "call me"},
        {"colors": ["green"]},
        {"colors": ["#000000"] * 3},
        {"font_family": "Arial"},
    ],
)
def test_brand_kit_validation(client: TestClient, body: dict) -> None:
    assert client.put("/api/v1/brand-kit", headers=register(client), json=body).status_code == 422


def test_brand_logo_must_be_your_own_logo_upload(client: TestClient) -> None:
    alice, bob = register(client), register(client)
    logo = upload(client, alice, Image.new("RGBA", (50, 50), (0, 0, 0, 255)), kind="logo", fmt="PNG")
    assert client.put("/api/v1/brand-kit", headers=bob, json={"logo_asset_id": logo}).status_code == 404
    photo = upload(client, alice, product_photo())
    assert client.put("/api/v1/brand-kit", headers=alice, json={"logo_asset_id": photo}).status_code == 422


# ------------------------------------------------------------------------------- batches


def template_doc(slug: str = "price-tag", background: dict | None = None) -> dict:
    t = next(t for t in load_seed_files() if t.slug == slug).document.model_dump(
        mode="json", exclude_none=True
    )
    if background:
        t["background"] = background
    return t


def run_batch(
    client: TestClient, auth: dict, assets: list[str], presets: list[str], doc: dict, **extra
) -> httpx.Response:
    return client.post(
        "/api/v1/batches", headers=auth | key(),
        json={"asset_ids": assets, "document": doc, "presets": presets, "price": "1,500", **extra},
    )  # fmt: skip


def test_batch_renders_every_photo_at_every_size_and_zips_them(client: TestClient) -> None:
    auth = register(client)
    client.put("/api/v1/brand-kit", headers=auth, json={"shop_name": "Abeba", "telegram_handle": "abebashop"})
    assets = [upload(client, auth, product_photo(c)) for c in [(30, 90, 200), (200, 40, 40), (20, 140, 60)]]
    r = run_batch(client, auth, assets, ["instagram_portrait", "story", "marketplace_white"], template_doc())
    assert r.status_code == 202, r.text

    batch = client.get(f"/api/v1/batches/{r.json()['job_id']}", headers=auth).json()
    assert (batch["status"], batch["progress"], batch["credits_reserved"]) == ("succeeded", 100, 0)
    assert [i["status"] for i in batch["items"]] == ["succeeded"] * 3
    sizes = {o["preset"]: (o["width"], o["height"]) for o in batch["items"][0]["outputs"]}
    assert sizes == {
        "instagram_portrait": (1080, 1350),
        "story": (1080, 1920),
        "marketplace_white": (2000, 2000),
    }
    img = Image.open(io.BytesIO(httpx.get(batch["items"][1]["outputs"][0]["url"]).content))
    assert img.size == (1080, 1350)

    z = zipfile.ZipFile(io.BytesIO(httpx.get(batch["zip_url"]).content))
    assert len(z.namelist()) == 9 and "photo-01/story.jpg" in z.namelist()
    assert client.get("/api/v1/me", headers=auth).json()["credits"] == 3  # no AI scene: free


def test_batch_ai_scene_is_charged_once_per_shape_not_per_photo(client: TestClient) -> None:
    auth = register(client)
    assets = [upload(client, auth, product_photo()) for _ in range(4)]
    scene = {"type": "scene", "preset": "wood-table", "seed": 7}
    # 4:5 and Telegram share one shape; the marketplace format never uses a scene -> 2 credits for 4 photos.
    r = run_batch(
        client,
        auth,
        assets,
        ["instagram_portrait", "telegram", "story", "marketplace_white"],
        template_doc(background=scene),
    )
    assert r.status_code == 202, r.text
    batch = client.get(f"/api/v1/batches/{r.json()['job_id']}", headers=auth).json()
    assert batch["status"] == "succeeded" and batch["credits_reserved"] == 2
    assert client.get("/api/v1/me", headers=auth).json()["credits"] == 1


def test_batch_without_enough_credits_is_refused_up_front(client: TestClient) -> None:
    auth = register(client)
    assert (
        client.post("/api/v1/scenes", headers=auth | key(), json={"preset": "marble"}).status_code == 202
    )  # 3 -> 2
    assets = [upload(client, auth, product_photo())]
    scene = {"type": "scene", "preset": "marble"}
    # 1:1, 4:5 and 9:16 are three shapes -> 3 credits needed, 2 left.
    r = run_batch(
        client,
        auth,
        assets,
        ["instagram_square", "instagram_portrait", "story"],
        template_doc(background=scene),
    )
    assert r.status_code == 402
    assert (r.json()["detail"]["balance"], r.json()["detail"]["required"]) == (2, 3)
    assert client.get("/api/v1/me", headers=auth).json()["credits"] == 2


def test_one_bad_photo_does_not_fail_the_batch(client: TestClient) -> None:
    auth = register(client)
    good = upload(client, auth, product_photo())
    blank = upload(client, auth, Image.new("RGB", (200, 200), (240, 240, 240)))  # no product to find
    job_id = run_batch(client, auth, [good, blank], ["telegram"], template_doc("new-stock")).json()["job_id"]
    batch = client.get(f"/api/v1/batches/{job_id}", headers=auth).json()
    assert batch["status"] == "succeeded"
    assert [(i["status"], i["error"]) for i in batch["items"]] == [
        ("succeeded", None),
        ("failed", "all_providers_failed"),
    ]
    assert len(zipfile.ZipFile(io.BytesIO(httpx.get(batch["zip_url"]).content)).namelist()) == 1


def test_batch_limits_and_ownership(client: TestClient) -> None:
    alice, bob = register(client), register(client)
    a = upload(client, alice, product_photo())
    assert run_batch(client, bob, [a], ["telegram"], template_doc()).status_code == 404
    too_many = [str(uuid.uuid4()) for _ in range(21)]
    assert run_batch(client, alice, too_many, ["telegram"], template_doc()).status_code == 422
    assert run_batch(client, alice, [a, a], ["telegram"], template_doc()).status_code == 422
    assert run_batch(client, alice, [a], ["poster"], template_doc()).status_code == 422
    assert (
        client.post(
            "/api/v1/batches",
            headers=alice,
            json={"asset_ids": [a], "document": template_doc(), "presets": ["telegram"]},
        ).status_code
        == 400
    )


def test_same_key_returns_the_same_batch(client: TestClient) -> None:
    auth = register(client)
    a = upload(client, auth, product_photo())
    k = key()
    body = {"asset_ids": [a], "document": template_doc(), "presets": ["telegram"]}
    first = client.post("/api/v1/batches", headers=auth | k, json=body)
    second = client.post("/api/v1/batches", headers=auth | k, json=body)
    assert (first.status_code, second.status_code) == (202, 200)
    assert first.json()["job_id"] == second.json()["job_id"]
