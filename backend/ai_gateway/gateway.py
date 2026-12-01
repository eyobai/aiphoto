"""The AI gateway: the only code path from the app to paid AI providers.

For every request, in this order:
  1. cache lookup by sha256(operation, input image hash, prompt, settings, primary model)
     -> a hit costs nothing and calls nothing;
  2. per-user rate limit (Redis);
  3. credit spend for paid operations (ledger, idempotent per job) -> refused before any API call;
  4. providers in order, each with a hard timeout; any error or timeout falls through to the next;
  5. every attempt is written to ai_calls (provider, model, latency, estimated USD cost, user);
  6. if every provider failed, the credits are refunded with a new ledger row.

Product pixels never come from a provider: for cut-outs only the alpha mask is taken from the
model and applied to the original photo.
"""

import concurrent.futures
import hashlib
import json
import logging
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any

import redis
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from ai_gateway import imaging
from ai_gateway.errors import (
    AllProvidersFailed,
    NotEnoughCredits,
    ProviderError,
    ProviderTimeout,
    RateLimited,
)
from ai_gateway.interfaces import BackgroundRemover, SceneGenerator
from ai_gateway.types import GatewayImage, ProviderImage, SceneRequest
from app.core.redis import hit_rate_limit
from app.models import AiCacheEntry, AiCall, Asset, AssetKind, AssetStatus
from app.services import credits

log = logging.getLogger("ai_gateway")

# Provider SDKs are blocking; run each call in a worker thread so a hard timeout is enforced even if
# an SDK ignores its own timeout setting.
_EXECUTOR = concurrent.futures.ThreadPoolExecutor(max_workers=16, thread_name_prefix="ai-provider")


class Storage:
    """The two storage calls the gateway needs (app.core.storage in production)."""

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        from app.core import storage

        storage.put_bytes(key, data, content_type)

    def get_bytes(self, key: str) -> bytes:
        from app.core import storage

        return storage.get_bytes(key)


@dataclass(frozen=True)
class GatewayLimits:
    timeout_seconds: float = 60.0
    scene_per_hour: int = 30
    cutout_per_hour: int = 60
    credits_per_scene: int = 1


def cache_key(operation: str, *, input_sha256: str, prompt: str, settings: dict[str, Any], model: str) -> str:
    payload = json.dumps(
        {"op": operation, "in": input_sha256, "prompt": prompt, "settings": settings, "model": model},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode()).hexdigest()


class AiGateway:
    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        redis_client: redis.Redis,
        scene_generators: Sequence[SceneGenerator],
        background_removers: Sequence[BackgroundRemover],
        limits: GatewayLimits = GatewayLimits(),
        store: Storage | None = None,
    ) -> None:
        self._sessions = session_factory
        self._redis = redis_client
        self.scene_generators = list(scene_generators)
        self.background_removers = list(background_removers)
        self.limits = limits
        self._store = store or Storage()

    # ------------------------------------------------------------------ scenes

    def generate_scene(
        self, *, user_id: uuid.UUID, request: SceneRequest, charge_key: str, job_id: uuid.UUID | None = None
    ) -> GatewayImage:
        """Generate a background. `charge_key` makes the credit spend idempotent (use the job id)."""
        if not self.scene_generators:
            raise AllProvidersFailed([])
        primary = self.scene_generators[0]
        key = cache_key(
            "generate_scene",
            input_sha256="",
            prompt=request.prompt,
            settings=request.cache_settings(),
            model=primary.model,
        )
        if hit := self._cache_hit(key, "generate_scene", user_id, job_id):
            return hit

        self._rate_limit(f"ai_scene:{user_id}", self.limits.scene_per_hour)
        spend_id = self._spend(user_id, self.limits.credits_per_scene, charge_key, job_id)

        def attempt(gen: SceneGenerator) -> ProviderImage:
            aspect = imaging.nearest_aspect(request.aspect_ratio, gen.supported_aspect_ratios)
            raw = gen.generate_scene(request, aspect_ratio=aspect, timeout=self.limits.timeout_seconds)
            # Normalising inside the attempt means an unreadable image also falls back.
            data, w, h = imaging.normalise_scene(raw.data, aspect=request.aspect_ratio, provider=gen.name)
            return replace(raw, data=data, mime_type="image/jpeg", meta={**raw.meta, "size": (w, h)})

        # Invariant: credits are kept only if an image is delivered. Any failure after the spend,
        # including our own storage or database trouble, refunds it.
        try:
            provider, result = self._first_success(
                "generate_scene",
                self.scene_generators,
                attempt,
                lambda g: g.estimated_cost_usd(request),
                user_id=user_id,
                job_id=job_id,
            )
            w, h = result.meta["size"]
            asset = self._save_system_asset(
                f"ai/scene/{key}.jpg", AssetKind.BACKGROUND, result.data, "image/jpeg", w, h
            )
            self._save_cache(key, "generate_scene", asset.id, provider, result.model)
        except Exception:
            self._refund(spend_id, "ai_scene_failed")
            raise

        return GatewayImage(
            asset_id=str(asset.id),
            storage_key=asset.storage_key,
            width=w,
            height=h,
            provider=provider,
            model=result.model,
            cache_hit=False,
            cost_usd=result.cost_usd,
            credits_spent=self.limits.credits_per_scene,
        )

    # --------------------------------------------------------------- cut-outs

    def remove_background(
        self, *, user_id: uuid.UUID, image: bytes, mime_type: str, job_id: uuid.UUID | None = None
    ) -> GatewayImage:
        """Server-side cut-out (free for the user, rate limited). Returns a user-owned RGBA PNG asset."""
        if not self.background_removers:
            raise AllProvidersFailed([])
        original = imaging.open_image(image, source="input")
        size = original.size
        input_sha = hashlib.sha256(image).hexdigest()
        primary = self.background_removers[0]
        key = cache_key(
            "remove_background", input_sha256=input_sha, prompt="", settings={}, model=primary.model
        )

        mask_key, provider, model, cost, cached = self._cached_mask(key, user_id, job_id)
        if mask_key is None:
            self._rate_limit(f"ai_cutout:{user_id}", self.limits.cutout_per_hour)

            def attempt(remover: BackgroundRemover) -> ProviderImage:
                raw = remover.remove_background(image, mime_type, timeout=self.limits.timeout_seconds)
                mask, _, _ = imaging.normalise_cutout(raw.data, size=size, provider=remover.name)
                return replace(raw, data=mask, mime_type="image/png")

            provider, result = self._first_success(
                "remove_background",
                self.background_removers,
                attempt,
                lambda r: r.estimated_cost_usd(),
                user_id=user_id,
                job_id=job_id,
            )
            mask = result.data
            mask_asset = self._save_system_asset(
                f"ai/mask/{key}.png", AssetKind.MASK, mask, "image/png", *size
            )
            self._save_cache(key, "remove_background", mask_asset.id, provider, result.model)
            mask_key, model, cost = mask_asset.storage_key, result.model, result.cost_usd
        else:
            mask = self._store.get_bytes(mask_key)

        cutout = imaging.apply_alpha(image, mask)
        asset_id = uuid.uuid4()
        storage_key = f"u/{user_id}/cutout/{asset_id}.png"
        self._store.put_bytes(storage_key, cutout, "image/png")
        with self._sessions() as db:
            db.add(
                Asset(
                    id=asset_id,
                    user_id=user_id,
                    kind=AssetKind.CUTOUT,
                    status=AssetStatus.READY,
                    storage_key=storage_key,
                    content_type="image/png",
                    sha256=hashlib.sha256(cutout).hexdigest(),
                    width=size[0],
                    height=size[1],
                    size_bytes=len(cutout),
                )
            )
            db.commit()
        return GatewayImage(
            asset_id=str(asset_id),
            storage_key=storage_key,
            width=size[0],
            height=size[1],
            provider=provider,
            model=model,
            cache_hit=cached,
            cost_usd=0.0 if cached else cost,
            credits_spent=0,
        )

    # ---------------------------------------------------------------- helpers

    def _first_success(
        self,
        operation: str,
        providers: Sequence[Any],
        attempt: Callable[[Any], ProviderImage],
        cost_of: Callable[[Any], float],
        *,
        user_id: uuid.UUID,
        job_id: uuid.UUID | None,
    ) -> tuple[str, ProviderImage]:
        errors: list[ProviderError] = []
        for p in providers:
            started = time.monotonic()
            future = _EXECUTOR.submit(attempt, p)
            try:
                result = future.result(timeout=self.limits.timeout_seconds)
            except concurrent.futures.TimeoutError:
                future.cancel()
                err: ProviderError = ProviderTimeout(
                    p.name, f"no answer in {self.limits.timeout_seconds:.0f}s"
                )
            except ProviderError as e:
                err = e
            except Exception as e:  # a provider bug must not break the fallback
                log.exception("unexpected error from %s", p.name)
                err = ProviderError(p.name, f"unexpected {type(e).__name__}")
            else:
                self._log_call(
                    operation, p.name, result.model, "ok", started, result.cost_usd, user_id, job_id
                )
                return p.name, result
            status = "timeout" if isinstance(err, ProviderTimeout) else "error"
            # A timed-out or failed call may still be billed by the provider; log the estimate as a
            # worst case only for timeouts (the request reached the provider).
            cost = cost_of(p) if status == "timeout" else 0.0
            self._log_call(operation, p.name, p.model, status, started, cost, user_id, job_id, error=str(err))
            log.warning("%s failed on %s: %s", operation, p.name, err)
            errors.append(err)
        raise AllProvidersFailed(errors)

    def _rate_limit(self, key: str, limit: int) -> None:
        if hit_rate_limit(self._redis, key, limit, 3600):
            ttl = self._redis.ttl(f"rl:{key}")
            raise RateLimited(retry_after_seconds=max(int(ttl), 1))

    def _spend(self, user_id: uuid.UUID, amount: int, charge_key: str, job_id: uuid.UUID | None) -> int:
        """Idempotent per charge_key. If an earlier spend under this key was refunded (the attempt
        failed), a new attempt is a new charge, so a retry never yields a free image."""
        with self._sessions() as db:
            key = charge_key
            for n in range(1, 100):
                if not credits.is_refunded(db, user_id, key):
                    break
                key = f"{charge_key}#{n}"
            try:
                entry = credits.spend(
                    db,
                    user_id,
                    amount,
                    reason="ai_scene",
                    idempotency_key=key,
                    ref=credits.Ref("job", str(job_id)) if job_id else None,
                )
            except credits.InsufficientCredits as e:
                db.rollback()
                raise NotEnoughCredits(balance=e.balance, required=e.required) from e
            db.commit()
            return entry.id

    def _refund(self, spend_id: int, reason: str) -> None:
        with self._sessions() as db:
            from app.models import CreditLedgerEntry

            entry = db.get(CreditLedgerEntry, spend_id)
            if entry is not None:
                credits.refund(db, entry, reason=reason)
                db.commit()

    def _cache_hit(
        self, key: str, operation: str, user_id: uuid.UUID, job_id: uuid.UUID | None
    ) -> GatewayImage | None:
        with self._sessions() as db:
            row = db.execute(
                select(AiCacheEntry, Asset)
                .join(Asset, Asset.id == AiCacheEntry.asset_id)
                .where(AiCacheEntry.key == key)
            ).first()
            if row is None:
                return None
            entry, asset = row
            entry.hit_count += 1
            db.add(
                self._call_row(operation, entry.provider, entry.model, "cache_hit", 0, 0.0, user_id, job_id)
            )
            db.commit()
            return GatewayImage(
                asset_id=str(asset.id),
                storage_key=asset.storage_key,
                width=asset.width or 0,
                height=asset.height or 0,
                provider=entry.provider,
                model=entry.model,
                cache_hit=True,
                cost_usd=0.0,
                credits_spent=0,
            )

    def _cached_mask(
        self, key: str, user_id: uuid.UUID, job_id: uuid.UUID | None
    ) -> tuple[str | None, str, str, float, bool]:
        hit = self._cache_hit(key, "remove_background", user_id, job_id)
        if hit is None:
            return None, "", "", 0.0, False
        return hit.storage_key, hit.provider, hit.model, 0.0, True

    def _save_system_asset(
        self, storage_key: str, kind: AssetKind, data: bytes, content_type: str, w: int, h: int
    ) -> Asset:
        self._store.put_bytes(storage_key, data, content_type)
        with self._sessions() as db:
            existing = db.scalar(select(Asset).where(Asset.storage_key == storage_key))
            if existing is not None:
                return existing
            asset = Asset(
                user_id=None,
                kind=kind,
                status=AssetStatus.READY,
                storage_key=storage_key,
                content_type=content_type,
                sha256=hashlib.sha256(data).hexdigest(),
                width=w,
                height=h,
                size_bytes=len(data),
            )
            db.add(asset)
            db.commit()
            return asset

    def _save_cache(self, key: str, operation: str, asset_id: uuid.UUID, provider: str, model: str) -> None:
        with self._sessions() as db:
            db.execute(
                insert(AiCacheEntry)
                .values(key=key, operation=operation, asset_id=asset_id, provider=provider, model=model)
                .on_conflict_do_nothing(index_elements=["key"])
            )
            db.commit()

    @staticmethod
    def _call_row(
        operation: str,
        provider: str,
        model: str,
        status: str,
        latency_ms: int,
        cost: float,
        user_id: uuid.UUID | None,
        job_id: uuid.UUID | None,
        error: str | None = None,
    ) -> AiCall:
        return AiCall(
            user_id=user_id,
            job_id=job_id,
            operation=operation,
            provider=provider,
            model=model,
            status=status,
            latency_ms=latency_ms,
            cost_usd=cost,
            cache_hit=status == "cache_hit",
            error=error,
        )

    def _log_call(
        self,
        operation: str,
        provider: str,
        model: str,
        status: str,
        started: float,
        cost: float,
        user_id: uuid.UUID | None,
        job_id: uuid.UUID | None,
        error: str | None = None,
    ) -> None:
        latency_ms = int((time.monotonic() - started) * 1000)
        log.info(
            "ai_call op=%s provider=%s model=%s status=%s latency_ms=%d cost_usd=%.5f user=%s",
            operation,
            provider,
            model,
            status,
            latency_ms,
            cost,
            user_id,
        )
        try:
            with self._sessions() as db:
                db.add(
                    self._call_row(
                        operation, provider, model, status, latency_ms, cost, user_id, job_id, error
                    )
                )
                db.commit()
        except Exception:  # logging must never fail the request
            log.exception("could not write ai_calls row")
