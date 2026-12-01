"""AI endpoints. Both create a queued job and return at once; the app polls GET /jobs/{id}.

Send an `Idempotency-Key` header (a UUID per user action). Retrying with the same key returns the
same job and never charges twice.
"""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from ai_gateway.errors import InvalidInput
from ai_gateway.prompts import PRESETS, build_scene_prompt
from app.api.v1.uploads import ready_asset
from app.core import storage
from app.core.config import get_settings
from app.core.db import get_db
from app.core.security import current_user
from app.models import Asset, AssetKind, Job, JobStatus, JobType, User
from app.services import credits
from app.services import jobs as job_service

router = APIRouter(tags=["ai"])


class SceneIn(BaseModel):
    preset: str | None = Field(default=None, max_length=64)
    prompt: str | None = Field(default=None, max_length=300)
    aspect_ratio: Literal["1:1", "4:5", "9:16", "3:4", "16:9"] = "1:1"
    size: Literal["1K", "2K"] = "1K"
    seed: int = Field(default=0, ge=0, le=2**31 - 1)

    @model_validator(mode="after")
    def _one_of(self) -> "SceneIn":
        if not self.preset and not (self.prompt and self.prompt.strip()):
            raise ValueError("give a preset or a prompt")
        return self


class CutoutIn(BaseModel):
    asset_id: uuid.UUID


class JobOut(BaseModel):
    job_id: str
    type: str
    status: str
    progress: int
    error: str | None
    result: dict | None


class PresetOut(BaseModel):
    slug: str
    name: dict[str, str]


def job_out(job: Job, db: Session) -> JobOut:
    result = dict(job.result) if job.result else None
    if job.status == JobStatus.SUCCEEDED and result and result.get("asset_id"):
        asset = db.get(Asset, uuid.UUID(result["asset_id"]))
        if asset is not None:
            result["url"] = storage.presign_get(asset.storage_key)
    return JobOut(
        job_id=str(job.id),
        type=job.type.value,
        status=job.status.value,
        progress=job.progress,
        error=job.error,
        result=result,
    )


def _idempotency(key: str | None) -> str:
    if not key or len(key) > 128:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Idempotency-Key header (max 128 chars) is required")
    return key


@router.get("/scene-presets", response_model=list[PresetOut])
def scene_presets() -> list[PresetOut]:
    return [PresetOut(slug=p.slug, name={"en": p.name_en, "am": p.name_am}) for p in PRESETS]


@router.post("/scenes", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
def create_scene(
    body: SceneIn,
    response: Response,
    idempotency_key: str | None = Header(default=None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> JobOut:
    key = _idempotency(idempotency_key)
    try:
        prompt = build_scene_prompt(preset=body.preset, user_prompt=body.prompt)
    except InvalidInput as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from e

    # Fast feedback; the gateway does the real, race-free check when it spends.
    needed = get_settings().credits_per_ai_scene
    balance = credits.get_balance(db, user.id)
    job, created = job_service.get_or_create_job(
        db,
        user_id=user.id,
        type=JobType.SCENE,
        input={"prompt": prompt, "aspect_ratio": body.aspect_ratio, "size": body.size, "seed": body.seed,
               "preset": body.preset, "user_prompt": body.prompt},
        idempotency_key=f"scene:{key}",
    )  # fmt: skip
    if created and balance < needed:
        db.rollback()
        raise HTTPException(
            status.HTTP_402_PAYMENT_REQUIRED,
            {"code": "insufficient_credits", "balance": balance, "required": needed},
        )
    db.commit()
    if created:
        from app.workers.tasks.ai import run_scene_job

        run_scene_job.delay(str(job.id))
        db.refresh(job)
    else:
        response.status_code = status.HTTP_200_OK
    return job_out(job, db)


@router.post("/cutouts", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
def create_cutout(
    body: CutoutIn,
    response: Response,
    idempotency_key: str | None = Header(default=None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> JobOut:
    """Server cut-out, used when the phone cannot cut out on its own (no ML Kit model, old phone)."""
    key = _idempotency(idempotency_key)
    ready_asset(db, user, body.asset_id, {AssetKind.ORIGINAL})
    job, created = job_service.get_or_create_job(
        db, user_id=user.id, type=JobType.CUTOUT, input={"asset_id": str(body.asset_id)},
        idempotency_key=f"cutout:{key}",
    )  # fmt: skip
    db.commit()
    if created:
        from app.workers.tasks.ai import run_cutout_job

        run_cutout_job.delay(str(job.id))
        db.refresh(job)
    else:
        response.status_code = status.HTTP_200_OK
    return job_out(job, db)


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)) -> JobOut:
    job = db.get(Job, job_id)
    if job is None or job.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
    return job_out(job, db)
