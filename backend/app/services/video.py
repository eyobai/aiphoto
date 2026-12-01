"""Video jobs: cut-outs, optional AI scene and voice-over through the gateway, then the frame renderer.

Credits are kept only if a video is delivered: the gateway refunds its own failures, and if anything fails
after a scene or voice was paid for (render, storage), those charges are refunded here.
"""

import hashlib
import io
import logging
import tempfile
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_gateway.gateway import AiGateway
from ai_gateway.prompts import build_scene_prompt
from ai_gateway.types import SceneRequest
from app.models import Asset, AssetKind, AssetStatus, CreditKind, CreditLedgerEntry, Job, JobStatus, User
from app.services import credits
from app.services.batch import Storage, load_brand
from app.services.document import SceneBackground
from app.video.render import VideoInputs, VideoRenderer
from app.video.storyboard import Storyboard

log = logging.getLogger(__name__)
WATERMARK = "AI Photo"
MAX_PHOTOS = 6


@dataclass
class VideoRunner:
    db: Session
    gateway: AiGateway
    store: Storage

    def run(self, job: Job, on_progress: Callable[[int], None] | None = None) -> None:
        def progress(p: int) -> None:
            job.progress = max(job.progress, p)
            self.db.commit()
            if on_progress:
                on_progress(job.progress)

        user = self.db.get(User, job.user_id)
        assert user is not None
        board = Storyboard.model_validate(job.input["storyboard"])
        asset_ids: list[str] = job.input["asset_ids"]
        try:
            products: list[Image.Image] = []
            for i, asset_id in enumerate(asset_ids):
                source = self.db.get(Asset, uuid.UUID(asset_id))
                assert source is not None
                cut = self.gateway.remove_background(
                    user_id=user.id, image=self.store.get_bytes(source.storage_key),
                    mime_type=source.content_type,
                    job_id=job.id,
                )  # fmt: skip
                products.append(Image.open(io.BytesIO(self.store.get_bytes(cut.storage_key))).convert("RGBA"))
                progress(5 + round(15 * (i + 1) / len(asset_ids)))

            scene = None
            if isinstance(board.background, SceneBackground):
                bg = board.background
                img = self.gateway.generate_scene(
                    user_id=user.id,
                    request=SceneRequest(
                        prompt=build_scene_prompt(preset=bg.preset, user_prompt=bg.prompt),
                        aspect_ratio=board.aspect, seed=bg.seed,  # type: ignore[arg-type]
                    ),
                    charge_key=f"job:{job.id}:scene",
                    job_id=job.id,
                )  # fmt: skip
                scene = Image.open(io.BytesIO(self.store.get_bytes(img.storage_key))).convert("RGB")
            progress(30)

            voice = None
            if board.voiceover:
                audio = self.gateway.synthesize_speech(
                    user_id=user.id, text=board.voiceover.text, voice=board.voiceover.voice,
                    charge_key=f"job:{job.id}:voice", job_id=job.id,
                )  # fmt: skip
                voice = self.store.get_bytes(audio.storage_key)
            progress(40)

            brand, images = load_brand(self.db, self.store, user.id)
            logo = images.get(brand.logo.key) if brand.logo else None
            inputs = VideoInputs(
                storyboard=board, products=products, scene=scene, brand=brand, logo=logo, voice_wav=voice,
                watermark=None if user.has_pro(datetime.now(UTC)) else WATERMARK,
            )  # fmt: skip
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / "video.mp4"
                poster = VideoRenderer(inputs).render(out, on_progress=lambda f: progress(40 + round(f * 55)))
                video = self._save(
                    user.id, f"u/{user.id}/video/{job.id}.mp4", out.read_bytes(), "video/mp4", board.size
                )
            cover = self._save(user.id, f"u/{user.id}/video/{job.id}.jpg", poster, "image/jpeg", board.size)
        except Exception:
            self.db.rollback()
            self._refund_job(job)
            raise

        job.result = {
            "asset_id": str(video.id),
            "poster_asset_id": str(cover.id),
            "duration": board.duration,
            "aspect": board.aspect,
            "credits_spent": self._spent(job),
        }
        job.status = JobStatus.SUCCEEDED
        job.progress = 100
        job.error = None
        job.finished_at = datetime.now(UTC)
        self.db.commit()

    def _save(
        self, user_id: uuid.UUID, key: str, data: bytes, content_type: str, size: tuple[int, int]
    ) -> Asset:
        self.store.put_bytes(key, data, content_type)
        asset = Asset(
            user_id=user_id, kind=AssetKind.EXPORT, status=AssetStatus.READY, storage_key=key,
            content_type=content_type,
            sha256=hashlib.sha256(data).hexdigest(), size_bytes=len(data), width=size[0], height=size[1],
        )  # fmt: skip
        self.db.add(asset)
        self.db.flush()
        return asset

    def _job_spends(self, job: Job) -> list[CreditLedgerEntry]:
        return list(
            self.db.scalars(
                select(CreditLedgerEntry).where(
                    CreditLedgerEntry.user_id == job.user_id,
                    CreditLedgerEntry.kind == CreditKind.SPEND,
                    CreditLedgerEntry.idempotency_key.like(f"job:{job.id}:%"),
                )
            )
        )

    def _spent(self, job: Job) -> int:
        return sum(
            -e.delta
            for e in self._job_spends(job)
            if not credits.is_refunded(self.db, job.user_id, e.idempotency_key)
        )

    def _refund_job(self, job: Job) -> None:
        for entry in self._job_spends(job):
            credits.refund(self.db, entry, reason="video_failed")
        self.db.commit()
