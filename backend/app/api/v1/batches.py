"""Batch mode API. POST creates the job (photos must already be uploaded); GET reports progress per photo."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.uploads import ready_asset
from app.core import storage
from app.core.db import get_db
from app.core.security import current_user
from app.models import Asset, AssetKind, BatchItem, Job, JobType, User
from app.services import credits
from app.services import jobs as job_service
from app.services.batch import MAX_PHOTOS, credits_needed
from app.services.document import Document

router = APIRouter(tags=["batch"])

PresetSlug = Literal["instagram_square", "instagram_portrait", "story", "telegram", "marketplace_white"]


class BatchIn(BaseModel):
    asset_ids: list[uuid.UUID] = Field(min_length=1, max_length=MAX_PHOTOS)
    document: Document
    presets: list[PresetSlug] = Field(min_length=1, max_length=5)
    price: str = Field(default="", max_length=40)

    @field_validator("asset_ids", "presets")
    @classmethod
    def _unique(cls, v: list) -> list:
        if len(set(v)) != len(v):
            raise ValueError("duplicates are not allowed")
        return v


class BatchOutput(BaseModel):
    preset: str
    url: str
    width: int
    height: int


class BatchItemOut(BaseModel):
    position: int
    status: str
    error: str | None
    outputs: list[BatchOutput]


class BatchOut(BaseModel):
    job_id: str
    status: str
    progress: int
    error: str | None
    credits_reserved: int
    items: list[BatchItemOut]
    zip_url: str | None


def batch_out(db: Session, job: Job) -> BatchOut:
    def url(asset_id: str) -> str:
        asset = db.get(Asset, uuid.UUID(asset_id))
        return storage.presign_get(asset.storage_key, ttl=3600) if asset else ""

    zip_id = (job.result or {}).get("zip_asset_id")
    return BatchOut(
        job_id=str(job.id),
        status=job.status.value,
        progress=job.progress,
        error=job.error,
        credits_reserved=job.input.get("credits", 0),
        items=[
            BatchItemOut(
                position=i.position,
                status=i.status.value,
                error=i.error,
                outputs=[
                    BatchOutput(
                        preset=o["preset"], url=url(o["asset_id"]), width=o["width"], height=o["height"]
                    )
                    for o in i.outputs
                ],
            )
            for i in job.items
        ],
        zip_url=url(zip_id) if zip_id else None,
    )


@router.post("/batches", response_model=BatchOut, status_code=status.HTTP_202_ACCEPTED)
def create_batch(
    body: BatchIn,
    response: Response,
    idempotency_key: str | None = Header(default=None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> BatchOut:
    if not idempotency_key or len(idempotency_key) > 128:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Idempotency-Key header (max 128 chars) is required")
    existing = db.scalar(
        select(Job).where(Job.user_id == user.id, Job.idempotency_key == f"batch:{idempotency_key}")
    )
    if existing is not None:
        response.status_code = status.HTTP_200_OK
        return batch_out(db, existing)

    for asset_id in body.asset_ids:
        ready_asset(db, user, asset_id, {AssetKind.ORIGINAL})
    needed = credits_needed(body.document, list(body.presets))
    balance = credits.get_balance(db, user.id)
    if needed > balance:
        raise HTTPException(
            status.HTTP_402_PAYMENT_REQUIRED,
            {"code": "insufficient_credits", "balance": balance, "required": needed},
        )

    job, _ = job_service.get_or_create_job(
        db,
        user_id=user.id,
        type=JobType.BATCH,
        input={
            "document": body.document.model_dump(mode="json", exclude_none=True),
            "presets": list(body.presets),
            "price": body.price,
            "credits": needed,
        },
        idempotency_key=f"batch:{idempotency_key}",
    )
    for position, asset_id in enumerate(body.asset_ids):
        db.add(BatchItem(job_id=job.id, position=position, input_asset_id=asset_id))
    db.commit()

    from app.workers.tasks.batch import run_batch_job

    run_batch_job.delay(str(job.id))
    db.refresh(job)
    return batch_out(db, job)


@router.get("/batches/{job_id}", response_model=BatchOut)
def get_batch(
    job_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> BatchOut:
    job = db.get(Job, job_id)
    if job is None or job.user_id != user.id or job.type != JobType.BATCH:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "batch not found")
    return batch_out(db, job)
