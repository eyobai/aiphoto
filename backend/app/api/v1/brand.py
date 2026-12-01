import uuid
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.api.v1.uploads import ready_asset
from app.core import storage
from app.core.db import get_db
from app.core.security import current_user
from app.models import Asset, AssetKind, BrandKit, User
from app.services.document import FONTS, HEX

router = APIRouter(tags=["brand kit"])


class BrandKitIn(BaseModel):
    shop_name: str | None = Field(default=None, max_length=80)
    telegram_handle: str | None = Field(default=None, pattern=r"^@?[A-Za-z0-9_]{4,32}$")
    phone: str | None = Field(default=None, pattern=r"^\+?[0-9 ()-]{6,20}$")
    colors: list[str] = Field(default_factory=list, max_length=2)
    font_family: str | None = None
    logo_asset_id: uuid.UUID | None = None
    auto_apply: bool = True

    @field_validator("colors")
    @classmethod
    def _colors(cls, v: list[str]) -> list[str]:
        for c in v:
            if not HEX.match(c):
                raise ValueError(f"not a colour: {c!r}")
        return [c.upper() for c in v]

    @field_validator("font_family")
    @classmethod
    def _font(cls, v: str | None) -> str | None:
        if v is not None and v not in FONTS:
            raise ValueError("unknown font")
        return v

    @field_validator("shop_name", "telegram_handle", "phone")
    @classmethod
    def _blank_is_none(cls, v: str | None) -> str | None:
        return v.strip() or None if v is not None else None


class BrandLogo(BaseModel):
    asset_id: str
    url: str
    width: int | None
    height: int | None


class BrandKitOut(BaseModel):
    shop_name: str | None
    telegram_handle: str | None
    phone: str | None
    colors: list[str]
    font_family: str | None
    auto_apply: bool
    logo: BrandLogo | None
    updated_at: datetime | None


def brand_out(db: Session, kit: BrandKit | None) -> BrandKitOut:
    if kit is None:
        return BrandKitOut(
            shop_name=None, telegram_handle=None, phone=None, colors=[], font_family=None,
            auto_apply=True, logo=None, updated_at=None,
        )  # fmt: skip
    logo = None
    if kit.logo_asset_id and (asset := db.get(Asset, kit.logo_asset_id)) is not None:
        logo = BrandLogo(
            asset_id=str(asset.id),
            url=storage.presign_get(asset.storage_key),
            width=asset.width,
            height=asset.height,
        )
    return BrandKitOut(
        shop_name=kit.shop_name, telegram_handle=kit.telegram_handle, phone=kit.phone, colors=kit.colors,
        font_family=kit.font_family, auto_apply=kit.auto_apply, logo=logo, updated_at=kit.updated_at,
    )  # fmt: skip


@router.get("/brand-kit", response_model=BrandKitOut)
def get_brand_kit(user: User = Depends(current_user), db: Session = Depends(get_db)) -> BrandKitOut:
    return brand_out(db, db.get(BrandKit, user.id))


@router.put("/brand-kit", response_model=BrandKitOut)
def put_brand_kit(
    body: BrandKitIn, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> BrandKitOut:
    if body.logo_asset_id is not None:
        ready_asset(db, user, body.logo_asset_id, {AssetKind.LOGO})
    kit = db.get(BrandKit, user.id) or BrandKit(user_id=user.id)
    handle = body.telegram_handle
    kit.shop_name = body.shop_name
    kit.telegram_handle = f"@{handle.lstrip('@')}" if handle else None
    kit.phone = body.phone
    kit.colors = body.colors
    kit.font_family = body.font_family
    kit.logo_asset_id = body.logo_asset_id
    kit.auto_apply = body.auto_apply
    db.add(kit)
    db.commit()
    db.refresh(kit)
    return brand_out(db, kit)
