"""Direct-to-storage uploads.

1. POST /uploads            -> asset id + presigned PUT URL
2. client PUTs the bytes    (retry freely; on expiry ask for a new URL with POST /uploads/{id}/url)
3. POST /uploads/{id}/complete -> server checks the object is a real image and marks it ready

Each step is safe to repeat, which is what matters on unstable mobile connections.
"""

import hashlib
import io
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core import storage
from app.core.db import get_db
from app.core.security import current_user
from app.models import Asset, AssetKind, AssetStatus, User

router = APIRouter(tags=["uploads"])

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 4096 * 4096
CONTENT_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
PIL_FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
ORIGINAL_RETENTION = timedelta(days=30)


class UploadIn(BaseModel):
    kind: Literal["original", "cutout", "mask", "logo", "background"]
    content_type: Literal["image/jpeg", "image/png", "image/webp"]
    size_bytes: int = Field(gt=0, le=MAX_UPLOAD_BYTES)


class UploadOut(BaseModel):
    asset_id: str
    upload_url: str
    headers: dict[str, str]


class AssetOut(BaseModel):
    asset_id: str
    kind: str
    status: str
    width: int | None
    height: int | None
    size_bytes: int | None
    url: str | None


def _own_asset(db: Session, user: User, asset_id: uuid.UUID) -> Asset:
    asset = db.get(Asset, asset_id)
    if asset is None or asset.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "asset not found")
    return asset


def asset_out(asset: Asset) -> AssetOut:
    return AssetOut(
        asset_id=str(asset.id),
        kind=asset.kind.value,
        status=asset.status.value,
        width=asset.width,
        height=asset.height,
        size_bytes=asset.size_bytes,
        url=storage.presign_get(asset.storage_key) if asset.status == AssetStatus.READY else None,
    )


@router.post("/uploads", response_model=UploadOut, status_code=status.HTTP_201_CREATED)
def create_upload(
    body: UploadIn, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> UploadOut:
    asset_id = uuid.uuid4()
    kind = AssetKind(body.kind)
    key = f"u/{user.id}/{kind.value}/{asset_id}.{CONTENT_TYPES[body.content_type]}"
    asset = Asset(
        id=asset_id,
        user_id=user.id,
        kind=kind,
        storage_key=key,
        content_type=body.content_type,
        size_bytes=body.size_bytes,
        expires_at=datetime.now(UTC) + ORIGINAL_RETENTION if kind == AssetKind.ORIGINAL else None,
    )
    db.add(asset)
    db.commit()
    return UploadOut(
        asset_id=str(asset_id),
        upload_url=storage.presign_put(key, body.content_type),
        headers={"Content-Type": body.content_type},
    )


@router.post("/uploads/{asset_id}/url", response_model=UploadOut)
def renew_upload_url(
    asset_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> UploadOut:
    asset = _own_asset(db, user, asset_id)
    if asset.status == AssetStatus.READY:
        raise HTTPException(status.HTTP_409_CONFLICT, "upload already complete")
    return UploadOut(
        asset_id=str(asset.id),
        upload_url=storage.presign_put(asset.storage_key, asset.content_type),
        headers={"Content-Type": asset.content_type},
    )


@router.post("/uploads/{asset_id}/complete", response_model=AssetOut)
def complete_upload(
    asset_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> AssetOut:
    asset = _own_asset(db, user, asset_id)
    if asset.status == AssetStatus.READY:
        return asset_out(asset)

    meta = storage.head(asset.storage_key)
    if meta is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "object not uploaded yet")
    if meta["ContentLength"] > MAX_UPLOAD_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "file too large")

    data = storage.get_bytes(asset.storage_key)
    try:
        with Image.open(io.BytesIO(data)) as img:
            if img.width * img.height > MAX_PIXELS:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "image too large (max 4096x4096)")
            if PIL_FORMATS.get(img.format or "") != asset.content_type:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, "content does not match content_type"
                )
            img.verify()
            width, height = img.width, img.height
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "not a valid image") from e

    asset.width, asset.height = width, height
    asset.size_bytes = len(data)
    asset.sha256 = hashlib.sha256(data).hexdigest()
    asset.status = AssetStatus.READY
    db.commit()
    return asset_out(asset)


@router.get("/assets/{asset_id}", response_model=AssetOut)
def get_asset(
    asset_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> AssetOut:
    return asset_out(_own_asset(db, user, asset_id))


def ready_asset(db: Session, user: User, asset_id: uuid.UUID, kinds: set[AssetKind] | None = None) -> Asset:
    """For other routers: an asset the user owns, fully uploaded, of an allowed kind."""
    asset = _own_asset(db, user, asset_id)
    if asset.status != AssetStatus.READY:
        raise HTTPException(status.HTTP_409_CONFLICT, f"asset {asset_id} is not uploaded yet")
    if kinds and asset.kind not in kinds:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"asset {asset_id} has the wrong kind")
    return asset
