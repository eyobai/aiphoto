"""Gateway behaviour with mocked providers: fallback, timeouts, cost log, credits, rate limits, cache."""

import io

import numpy as np
import pytest
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_gateway.errors import AllProvidersFailed, NotEnoughCredits, RateLimited
from ai_gateway.gateway import AiGateway, GatewayLimits
from ai_gateway.providers.mock import MockBackgroundRemover, MockBehaviour, MockSceneGenerator
from ai_gateway.types import SceneRequest, ratio_value
from app.core.db import get_session_factory
from app.core.redis import get_redis
from app.models import AiCall, CreditLedgerEntry, User
from app.services import credits

pytestmark = pytest.mark.db


class MemoryStore:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        self.objects[key] = data

    def get_bytes(self, key: str) -> bytes:
        return self.objects[key]

    def exists(self, key: str) -> bool:
        return key in self.objects


@pytest.fixture
def store() -> MemoryStore:
    return MemoryStore()


def make_gateway(store: MemoryStore, generators=None, removers=None, **limits) -> AiGateway:
    return AiGateway(
        session_factory=get_session_factory(),
        redis_client=get_redis(),
        scene_generators=generators if generators is not None else [MockSceneGenerator("primary")],
        background_removers=removers if removers is not None else [MockBackgroundRemover()],
        limits=GatewayLimits(**{"timeout_seconds": 2.0, **limits}),
        store=store,
    )


def user_with_credits(db: Session, amount: int) -> User:
    user = User()
    db.add(user)
    db.commit()
    if amount:
        credits.grant(db, user.id, amount, reason="test", idempotency_key="seed")
        db.commit()
    return user


def calls(db: Session) -> list[AiCall]:
    db.expire_all()
    return list(db.scalars(select(AiCall).order_by(AiCall.id)))


def ledger(db: Session, user: User) -> list[tuple[str, int]]:
    db.expire_all()
    rows = db.scalars(
        select(CreditLedgerEntry).where(CreditLedgerEntry.user_id == user.id).order_by(CreditLedgerEntry.id)
    )
    return [(r.kind.value, r.delta) for r in rows]


REQ = SceneRequest(prompt="marble table", aspect_ratio="1:1", seed=42)


# ---------------------------------------------------------------------------- scenes


def test_scene_uses_primary_charges_once_and_logs_cost(db: Session, store: MemoryStore) -> None:
    user = user_with_credits(db, 3)
    primary = MockSceneGenerator("primary", cost_usd=0.045)
    gw = make_gateway(store, [primary, MockSceneGenerator("fallback")])

    img = gw.generate_scene(user_id=user.id, request=REQ, charge_key="job:1")

    assert (img.provider, img.cache_hit, img.credits_spent) == ("primary", False, 1)
    assert img.storage_key in store.objects
    assert ledger(db, user) == [("grant", 3), ("spend", -1)]
    [call] = calls(db)
    assert (call.provider, call.status, call.user_id, float(call.cost_usd)) == (
        "primary",
        "ok",
        user.id,
        0.045,
    )
    assert call.latency_ms >= 0


def test_falls_back_when_primary_errors(db: Session, store: MemoryStore) -> None:
    user = user_with_credits(db, 3)
    gw = make_gateway(
        store,
        [MockSceneGenerator("primary", MockBehaviour(always_fail=True)), MockSceneGenerator("fallback")],
    )

    img = gw.generate_scene(user_id=user.id, request=REQ, charge_key="job:1")

    assert img.provider == "fallback"
    assert [(c.provider, c.status) for c in calls(db)] == [("primary", "error"), ("fallback", "ok")]
    assert ledger(db, user) == [("grant", 3), ("spend", -1)]  # charged once, not per attempt


def test_falls_back_when_primary_times_out(db: Session, store: MemoryStore) -> None:
    user = user_with_credits(db, 3)
    slow = MockSceneGenerator("primary", MockBehaviour(delay_seconds=1.5), cost_usd=0.045)
    gw = make_gateway(store, [slow, MockSceneGenerator("fallback")], timeout_seconds=0.3)

    img = gw.generate_scene(user_id=user.id, request=REQ, charge_key="job:1")

    assert img.provider == "fallback"
    first, second = calls(db)
    assert (first.provider, first.status) == ("primary", "timeout")
    assert float(first.cost_usd) == 0.045  # a timed-out call may still be billed: log worst case
    assert 250 <= first.latency_ms < 1500
    assert (second.provider, second.status) == ("fallback", "ok")


def test_all_providers_failing_refunds_the_credits(db: Session, store: MemoryStore) -> None:
    user = user_with_credits(db, 1)
    gw = make_gateway(
        store,
        [
            MockSceneGenerator("primary", MockBehaviour(always_fail=True)),
            MockSceneGenerator("fallback", MockBehaviour(reject=True)),
        ],
    )

    with pytest.raises(AllProvidersFailed) as exc:
        gw.generate_scene(user_id=user.id, request=REQ, charge_key="job:1")

    assert [e.provider for e in exc.value.errors] == ["primary", "fallback"]
    assert ledger(db, user) == [("grant", 1), ("spend", -1), ("refund", 1)]
    assert credits.get_balance(db, user.id) == 1
    assert not store.objects


def test_no_credits_means_no_provider_call(db: Session, store: MemoryStore) -> None:
    user = user_with_credits(db, 0)
    primary = MockSceneGenerator("primary")
    gw = make_gateway(store, [primary])

    with pytest.raises(NotEnoughCredits):
        gw.generate_scene(user_id=user.id, request=REQ, charge_key="job:1")

    assert primary.behaviour.calls == 0
    assert calls(db) == []


def test_rate_limit_is_checked_before_calling(db: Session, store: MemoryStore) -> None:
    user = user_with_credits(db, 10)
    primary = MockSceneGenerator("primary")
    gw = make_gateway(store, [primary], scene_per_hour=2)

    for i in range(2):
        gw.generate_scene(user_id=user.id, request=SceneRequest(prompt="p", seed=i), charge_key=f"job:{i}")
    with pytest.raises(RateLimited) as exc:
        gw.generate_scene(user_id=user.id, request=SceneRequest(prompt="p", seed=99), charge_key="job:99")

    assert 0 < exc.value.retry_after_seconds <= 3600
    assert primary.behaviour.calls == 2
    assert credits.get_balance(db, user.id) == 8


def test_identical_request_is_served_from_cache_for_free(db: Session, store: MemoryStore) -> None:
    alice, bob = user_with_credits(db, 3), user_with_credits(db, 3)
    primary = MockSceneGenerator("primary")
    gw = make_gateway(store, [primary])

    first = gw.generate_scene(user_id=alice.id, request=REQ, charge_key="job:a")
    again = gw.generate_scene(user_id=bob.id, request=REQ, charge_key="job:b")
    other_seed = gw.generate_scene(
        user_id=bob.id, request=SceneRequest(prompt=REQ.prompt, seed=7), charge_key="job:c"
    )

    assert primary.behaviour.calls == 2
    assert again.cache_hit and again.asset_id == first.asset_id and again.credits_spent == 0
    assert not other_seed.cache_hit
    assert credits.get_balance(db, bob.id) == 2
    assert [c.status for c in calls(db)] == ["ok", "cache_hit", "ok"]


def test_retry_after_a_crash_reuses_the_charge(db: Session, store: MemoryStore) -> None:
    """Worker crashed after the spend was committed: the retry must not charge again."""
    user = user_with_credits(db, 3)
    gw = make_gateway(store)
    credits.spend(db, user.id, 1, reason="ai_scene", idempotency_key="job:1")  # the crashed attempt's charge
    db.commit()

    img = gw.generate_scene(user_id=user.id, request=REQ, charge_key="job:1")

    assert img.credits_spent == 1
    assert ledger(db, user) == [("grant", 3), ("spend", -1)]


def test_retry_after_a_refunded_failure_is_charged_again(db: Session, store: MemoryStore) -> None:
    """A failed (refunded) attempt must not make the next attempt with the same key free."""
    user = user_with_credits(db, 3)
    gw = make_gateway(store, [MockSceneGenerator("primary", MockBehaviour(fail_times=1))])

    with pytest.raises(AllProvidersFailed):
        gw.generate_scene(user_id=user.id, request=REQ, charge_key="job:1")
    gw.generate_scene(user_id=user.id, request=REQ, charge_key="job:1")

    assert ledger(db, user) == [("grant", 3), ("spend", -1), ("refund", 1), ("spend", -1)]
    assert credits.get_balance(db, user.id) == 2


def test_storage_failure_after_success_refunds(db: Session, store: MemoryStore) -> None:
    user = user_with_credits(db, 1)

    class BrokenStore(MemoryStore):
        def put_bytes(self, key, data, content_type):
            raise ConnectionError("S3 down")

    gw = make_gateway(BrokenStore())
    with pytest.raises(ConnectionError):
        gw.generate_scene(user_id=user.id, request=REQ, charge_key="job:1")
    assert credits.get_balance(db, user.id) == 1


def test_unreadable_provider_image_falls_back(db: Session, store: MemoryStore) -> None:
    user = user_with_credits(db, 1)

    class Garbage(MockSceneGenerator):
        def generate_scene(self, request, *, aspect_ratio, timeout):
            out = super().generate_scene(request, aspect_ratio=aspect_ratio, timeout=timeout)
            return type(out)(b"not an image", "image/png", out.model, out.cost_usd)

    gw = make_gateway(store, [Garbage("primary"), MockSceneGenerator("fallback")])
    assert gw.generate_scene(user_id=user.id, request=REQ, charge_key="j").provider == "fallback"


@pytest.mark.parametrize("aspect", ["4:5", "9:16", "1:1", "16:9"])
def test_output_has_the_exact_aspect_ratio_even_if_provider_lacks_it(
    db: Session, store: MemoryStore, aspect: str
) -> None:
    user = user_with_credits(db, 3)
    # Like FLUX Kontext: no 4:5
    gen = MockSceneGenerator("flux_like", supported_aspect_ratios=("1:1", "3:4", "9:16", "16:9"))
    gw = make_gateway(store, [gen])

    img = gw.generate_scene(
        user_id=user.id, request=SceneRequest(prompt="p", aspect_ratio=aspect), charge_key="j"
    )

    decoded = Image.open(io.BytesIO(store.objects[img.storage_key]))
    assert decoded.format == "JPEG"
    assert abs(decoded.width / decoded.height - ratio_value(aspect)) < 0.01


def test_no_generators_configured(db: Session, store: MemoryStore) -> None:
    user = user_with_credits(db, 3)
    with pytest.raises(AllProvidersFailed):
        make_gateway(store, []).generate_scene(user_id=user.id, request=REQ, charge_key="j")
    assert credits.get_balance(db, user.id) == 3


# -------------------------------------------------------------------------- cut-outs


def product_photo() -> bytes:
    """A red square on a light grey background."""
    img = Image.new("RGB", (200, 160), (235, 235, 235))
    img.paste((200, 20, 20), (60, 40, 140, 120))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def test_cutout_keeps_original_pixels_and_only_takes_alpha(db: Session, store: MemoryStore) -> None:
    user = user_with_credits(db, 0)  # cut-outs are free
    photo = product_photo()

    class TamperingRemover(MockBackgroundRemover):
        """Returns correct alpha but altered colours; the gateway must ignore the colours."""

        def remove_background(self, image, mime_type, *, timeout):
            out = super().remove_background(image, mime_type, timeout=timeout)
            img = Image.open(io.BytesIO(out.data)).convert("RGBA")
            arr = np.asarray(img).copy()
            arr[..., :3] = 0
            buf = io.BytesIO()
            Image.fromarray(arr, "RGBA").save(buf, "PNG")
            return type(out)(buf.getvalue(), out.mime_type, out.model, out.cost_usd)

    gw = make_gateway(store, removers=[TamperingRemover()])
    img = gw.remove_background(user_id=user.id, image=photo, mime_type="image/png")

    cut = np.asarray(Image.open(io.BytesIO(store.objects[img.storage_key])).convert("RGBA"))
    orig = np.asarray(Image.open(io.BytesIO(photo)).convert("RGB"))
    assert cut.shape[:2] == orig.shape[:2]
    assert (cut[80, 100, :3] == orig[80, 100]).all()  # product pixel untouched
    assert cut[80, 100, 3] == 255 and cut[5, 5, 3] == 0
    assert credits.get_balance(db, user.id) == 0
    assert ledger(db, user) == []


def test_cutout_cache_hit_skips_provider(db: Session, store: MemoryStore) -> None:
    user = user_with_credits(db, 0)
    remover = MockBackgroundRemover()
    gw = make_gateway(store, removers=[remover])

    a = gw.remove_background(user_id=user.id, image=product_photo(), mime_type="image/png")
    b = gw.remove_background(user_id=user.id, image=product_photo(), mime_type="image/png")

    assert remover.behaviour.calls == 1
    assert not a.cache_hit and b.cache_hit
    assert a.asset_id != b.asset_id  # each request gets its own user-owned cut-out


def test_cutout_rate_limited(db: Session, store: MemoryStore) -> None:
    user = user_with_credits(db, 0)
    gw = make_gateway(store, cutout_per_hour=1)
    gw.remove_background(user_id=user.id, image=product_photo(), mime_type="image/png")
    other = Image.new("RGB", (50, 50), "white")
    other.paste((0, 0, 255), (10, 10, 40, 40))
    buf = io.BytesIO()
    other.save(buf, "PNG")
    with pytest.raises(RateLimited):
        gw.remove_background(user_id=user.id, image=buf.getvalue(), mime_type="image/png")


def test_cutout_with_no_subject_fails_cleanly(db: Session, store: MemoryStore) -> None:
    user = user_with_credits(db, 0)
    blank = io.BytesIO()
    Image.new("RGB", (64, 64), "white").save(blank, "PNG")
    with pytest.raises(AllProvidersFailed):
        make_gateway(store).remove_background(user_id=user.id, image=blank.getvalue(), mime_type="image/png")


def test_cache_entry_whose_file_is_gone_is_regenerated(db: Session, store: MemoryStore) -> None:
    """Storage wiped or expired while the cache row stayed: the next request regenerates instead of failing."""
    user = user_with_credits(db, 0)
    remover = MockBackgroundRemover()
    gw = make_gateway(store, removers=[remover])
    gw.remove_background(user_id=user.id, image=product_photo(), mime_type="image/png")
    store.objects.clear()

    again = gw.remove_background(user_id=user.id, image=product_photo(), mime_type="image/png")

    assert not again.cache_hit and remover.behaviour.calls == 2
    assert again.storage_key in store.objects
    third = gw.remove_background(user_id=user.id, image=product_photo(), mime_type="image/png")
    assert third.cache_hit  # cached again
