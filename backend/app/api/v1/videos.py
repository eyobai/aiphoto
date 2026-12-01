"""Video ads: the AI director proposes three storyboards, the seller edits one, the server renders an MP4."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_gateway.errors import RateLimited
from ai_gateway.factory import get_gateway
from app.api.v1.uploads import ready_asset
from app.core import storage
from app.core.config import get_settings
from app.core.db import get_db
from app.core.security import current_user
from app.models import Asset, AssetKind, BrandKit, Job, JobType, User
from app.services import credits
from app.services import jobs as job_service
from app.services.video import MAX_PHOTOS
from app.video.director import Angle, Brief, direct
from app.video.storyboard import Storyboard

router = APIRouter(tags=["video"])


class DirectorOut(BaseModel):
    angles: list[Angle]
    source: str  # "ai", "mixed" or "rules"
    credits_per_scene: int
    credits_per_voice: int


class VideoIn(BaseModel):
    asset_ids: list[uuid.UUID] = Field(min_length=1, max_length=MAX_PHOTOS)
    storyboard: Storyboard

    @field_validator("asset_ids")
    @classmethod
    def _unique(cls, v: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(set(v)) != len(v):
            raise ValueError("duplicates are not allowed")
        return v


class VideoOut(BaseModel):
    job_id: str
    status: str
    progress: int
    error: str | None
    credits_needed: int
    video_url: str | None
    poster_url: str | None
    result: dict[str, Any] | None


def video_out(db: Session, job: Job) -> VideoOut:
    result = job.result or {}

    def url(key: str) -> str | None:
        asset_id = result.get(key)
        asset = db.get(Asset, uuid.UUID(asset_id)) if asset_id else None
        return storage.presign_get(asset.storage_key, ttl=3600) if asset else None

    return VideoOut(
        job_id=str(job.id), status=job.status.value, progress=job.progress, error=job.error,
        credits_needed=job.input.get("credits", 0), video_url=url("asset_id"),
        poster_url=url("poster_asset_id"),
        result=job.result,
    )  # fmt: skip


@router.post("/videos/director", response_model=DirectorOut)
def director(brief: Brief, user: User = Depends(current_user), db: Session = Depends(get_db)) -> DirectorOut:
    """Three ad angles for the seller's answers. Free; rate limited; falls back to built-in rules."""
    kit = db.get(BrandKit, user.id)
    if kit and kit.colors and brief.accent == Brief.model_fields["accent"].default:
        brief = brief.model_copy(update={"accent": kit.colors[0]})
    try:
        angles, source = direct(get_gateway(), user.id, brief)
    except RateLimited as e:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, {"code": "rate_limited", "retry_after": e.retry_after_seconds}
        ) from e
    s = get_settings()
    return DirectorOut(
        angles=angles, source=source, credits_per_scene=s.credits_per_ai_scene, credits_per_voice=1
    )


@router.post("/videos", response_model=VideoOut, status_code=status.HTTP_202_ACCEPTED)
def create_video(
    body: VideoIn,
    response: Response,
    idempotency_key: str | None = Header(default=None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> VideoOut:
    if not idempotency_key or len(idempotency_key) > 128:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Idempotency-Key header (max 128 chars) is required")
    existing = db.scalar(
        select(Job).where(Job.user_id == user.id, Job.idempotency_key == f"video:{idempotency_key}")
    )
    if existing is not None:
        response.status_code = status.HTTP_200_OK
        return video_out(db, existing)

    for asset_id in body.asset_ids:
        ready_asset(db, user, asset_id, {AssetKind.ORIGINAL})
    if max(body.storyboard.photos_used()) >= len(body.asset_ids):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "a shot uses a photo number that was not uploaded"
        )
    needed = body.storyboard.credits_needed(get_settings().credits_per_ai_scene, 1)
    balance = credits.get_balance(db, user.id)
    if needed > balance:
        raise HTTPException(
            status.HTTP_402_PAYMENT_REQUIRED,
            {"code": "insufficient_credits", "balance": balance, "required": needed},
        )
    job, _ = job_service.get_or_create_job(
        db,
        user_id=user.id,
        type=JobType.VIDEO,
        input={
            "asset_ids": [str(a) for a in body.asset_ids],
            "storyboard": body.storyboard.model_dump(mode="json"),
            "credits": needed,
        },
        idempotency_key=f"video:{idempotency_key}",
    )
    db.commit()
    from app.workers.tasks.video import run_video_job

    run_video_job.delay(str(job.id))
    db.refresh(job)
    return video_out(db, job)


@router.get("/videos/{job_id}", response_model=VideoOut)
def get_video(
    job_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> VideoOut:
    job = db.get(Job, job_id)
    if job is None or job.user_id != user.id or job.type != JobType.VIDEO:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "video not found")
    return video_out(db, job)
