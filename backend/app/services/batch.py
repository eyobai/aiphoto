"""Batch mode: the same design (template or background) applied to up to 20 product photos.

Per job: AI scene backgrounds are generated once per output shape (and charged once per shape, not per photo).
Per photo: server cut-out (cached, free) -> product placed by the standard rule -> each export size
rendered -> stored. One photo failing does not fail the others. At the end everything is zipped
for one download.
"""

import hashlib
import io
import logging
import uuid
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_gateway.errors import GatewayError
from ai_gateway.gateway import AiGateway
from ai_gateway.prompts import build_scene_prompt
from ai_gateway.types import SceneRequest
from app.compositing import PRESETS, encode_jpeg
from app.core.config import get_settings
from app.models import (
    Asset,
    AssetKind,
    AssetStatus,
    BatchItem,
    BrandKit,
    CreditKind,
    CreditLedgerEntry,
    Job,
    JobStatus,
    User,
)
from app.rendering.render import adapt_to_aspect, marketplace, product_aspect, render
from app.services import credits
from app.services.document import (
    Document,
    ImageBackground,
    ImageRef,
    ProductLayer,
    SceneBackground,
    place_product,
)
from app.services.templates import Brand, resolve

log = logging.getLogger(__name__)

MAX_PHOTOS = 20
WATERMARK = "AI Photo"


class Storage:
    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        from app.core import storage

        storage.put_bytes(key, data, content_type)

    def get_bytes(self, key: str) -> bytes:
        from app.core import storage

        return storage.get_bytes(key)


def scene_aspects(presets: list[str]) -> list[str]:
    """Shapes that need an AI background (the marketplace format is always plain white)."""
    seen: list[str] = []
    for slug in presets:
        if slug != "marketplace_white" and (a := PRESETS[slug].aspect_ratio) not in seen:
            seen.append(a)
    return seen


def credits_needed(doc: Document, presets: list[str]) -> int:
    if not isinstance(doc.background, SceneBackground):
        return 0
    return len(scene_aspects(presets)) * get_settings().credits_per_ai_scene


def load_brand(db: Session, store: Storage, user_id: uuid.UUID) -> tuple[Brand, dict[str, Image.Image]]:
    """The seller's brand kit as template values, plus the decoded logo keyed by its ImageRef key."""
    kit = db.get(BrandKit, user_id)
    if kit is None:
        return Brand(), {}
    logo_ref = None
    images: dict[str, Image.Image] = {}
    if kit.logo_asset_id and (asset := db.get(Asset, kit.logo_asset_id)) is not None:
        logo_ref = ImageRef(asset_id=str(asset.id))
        images[logo_ref.key] = Image.open(io.BytesIO(store.get_bytes(asset.storage_key))).convert("RGBA")
    brand = Brand(
        shop_name=kit.shop_name or "", telegram=kit.telegram_handle or "", phone=kit.phone or "",
        colors=list(kit.colors), logo=logo_ref,
    )  # fmt: skip
    return brand, images


@dataclass
class BatchRunner:
    db: Session
    gateway: AiGateway
    store: Storage

    def run(self, job: Job, on_progress: Callable[[int], None] | None = None) -> None:
        user = self.db.get(User, job.user_id)
        assert user is not None
        doc = Document.model_validate(job.input["document"])
        presets: list[str] = job.input["presets"]
        brand, images = self._brand(user.id)
        doc = resolve(doc, brand, None, price=job.input.get("price", ""))
        watermark = None if user.has_pro(datetime.now(UTC)) else WATERMARK

        backgrounds = self._backgrounds(job, doc, presets, images)  # aspect -> Document with that background

        items = list(job.items)
        for done, item in enumerate(items, start=1):
            try:
                self._render_item(job, item, doc, backgrounds, presets, images, watermark)
                item.status = JobStatus.SUCCEEDED
            except GatewayError as e:
                item.status, item.error = JobStatus.FAILED, e.code
            except Exception:  # one bad photo must not stop the batch
                log.exception("batch %s item %s failed", job.id, item.position)
                item.status, item.error = JobStatus.FAILED, "internal_error"
            job.progress = 5 + round(done / len(items) * 90)
            self.db.commit()
            if on_progress:
                on_progress(job.progress)

        ok = [i for i in items if i.status == JobStatus.SUCCEEDED]
        zip_id = self._zip(job, ok) if ok else None
        job.result = {
            "succeeded": len(ok),
            "failed": len(items) - len(ok),
            "zip_asset_id": str(zip_id) if zip_id else None,
        }
        job.status = JobStatus.SUCCEEDED if ok else JobStatus.FAILED
        job.error = None if ok else "all_items_failed"
        job.progress = 100
        job.finished_at = datetime.now(UTC)
        self.db.commit()

    # ------------------------------------------------------------------------------------

    def _brand(self, user_id: uuid.UUID) -> tuple[Brand, dict[str, Image.Image]]:
        return load_brand(self.db, self.store, user_id)

    def _backgrounds(
        self, job: Job, doc: Document, presets: list[str], images: dict[str, Image.Image]
    ) -> dict[str, Document]:
        """AI scene: one generation per shape, charged per shape. If any fails, every scene of this job is
        refunded and the error is raised (a batch with half the backgrounds missing is not what was asked)."""
        bg = doc.background
        if not isinstance(bg, SceneBackground):
            return {}
        prompt = build_scene_prompt(preset=bg.preset, user_prompt=bg.prompt)
        out: dict[str, Document] = {}
        try:
            for aspect in scene_aspects(presets):
                img = self.gateway.generate_scene(
                    user_id=job.user_id,
                    request=SceneRequest(prompt=prompt, aspect_ratio=aspect, seed=bg.seed),  # type: ignore[arg-type]
                    charge_key=f"job:{job.id}:{aspect}",
                    job_id=job.id,
                )
                ref = ImageRef(asset_id=img.asset_id)
                images[ref.key] = Image.open(io.BytesIO(self.store.get_bytes(img.storage_key))).convert("RGB")
                out[aspect] = doc.model_copy(update={"background": ImageBackground(type="image", image=ref)})
        except GatewayError:
            self._refund_scenes(job)
            raise
        return out

    def _refund_scenes(self, job: Job) -> None:
        spends = self.db.scalars(
            select(CreditLedgerEntry).where(
                CreditLedgerEntry.user_id == job.user_id,
                CreditLedgerEntry.kind == CreditKind.SPEND,
                CreditLedgerEntry.idempotency_key.like(f"job:{job.id}:%"),
            )
        )
        for entry in list(spends):
            credits.refund(self.db, entry, reason="batch_scene_failed")
        self.db.commit()

    def _render_item(
        self,
        job: Job,
        item: BatchItem,
        doc: Document,
        backgrounds: dict[str, Document],
        presets: list[str],
        images: dict[str, Image.Image],
        watermark: str | None,
    ) -> None:
        item.status = JobStatus.RUNNING
        self.db.commit()
        source = self.db.get(Asset, item.input_asset_id)
        assert source is not None
        cut = self.gateway.remove_background(
            user_id=job.user_id,
            image=self.store.get_bytes(source.storage_key),
            mime_type=source.content_type,
            job_id=job.id,
        )
        product = Image.open(io.BytesIO(self.store.get_bytes(cut.storage_key))).convert("RGBA")
        ref = ImageRef(local=f"product-{item.position}")
        local_images = {**images, ref.key: product}
        p_aspect = product_aspect(product)
        slot = doc.product()
        shadow = slot.shadow if slot else "contact"

        outputs = []
        for slug in presets:
            preset = PRESETS[slug]
            target = preset.width / preset.height
            base = backgrounds.get(preset.aspect_ratio, doc)
            if slug == "marketplace_white":
                placed = place_product(ref, p_aspect, 1.0, shadow="none")
                design = marketplace(base.model_copy(update={"layers": [placed]}), p_aspect)
            else:
                design = adapt_to_aspect(base, target)
                placed = place_product(ref, p_aspect, target, shadow=shadow)
                layers = [placed if isinstance(layer, ProductLayer) else layer for layer in design.layers]
                if slot is None:
                    layers.insert(0, placed)
                design = design.model_copy(update={"layers": layers})
            image = render(design, preset.size, local_images, watermark=watermark)
            data = encode_jpeg(image, preset.max_bytes)
            asset = self._save(
                job.user_id,
                f"u/{job.user_id}/export/{job.id}/{item.position:02d}_{slug}.jpg",
                data,
                "image/jpeg",
                image.size,
            )
            outputs.append(
                {"preset": slug, "asset_id": str(asset.id), "width": image.width, "height": image.height}
            )
        item.outputs = outputs

    def _save(
        self, user_id: uuid.UUID, key: str, data: bytes, content_type: str, size: tuple[int, int] | None
    ) -> Asset:
        self.store.put_bytes(key, data, content_type)
        asset = Asset(
            user_id=user_id, kind=AssetKind.EXPORT, status=AssetStatus.READY, storage_key=key,
            content_type=content_type,
            sha256=hashlib.sha256(data).hexdigest(), size_bytes=len(data),
            width=size[0] if size else None, height=size[1] if size else None,
        )  # fmt: skip
        self.db.add(asset)
        self.db.flush()
        return asset

    def _zip(self, job: Job, items: list[BatchItem]) -> uuid.UUID:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as z:  # JPEGs don't compress further
            for item in items:
                for out in item.outputs:
                    asset = self.db.get(Asset, uuid.UUID(out["asset_id"]))
                    z.writestr(
                        f"photo-{item.position + 1:02d}/{out['preset']}.jpg",
                        self.store.get_bytes(asset.storage_key),
                    )
        asset = self._save(
            job.user_id, f"u/{job.user_id}/export/{job.id}/all.zip", buf.getvalue(), "application/zip", None
        )
        return asset.id
