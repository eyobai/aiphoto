from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.redis import get_redis, hit_rate_limit
from app.core.security import current_user, new_device_token
from app.models import DeviceToken, User
from app.services import credits

router = APIRouter(tags=["devices"])


class DeviceRegisterIn(BaseModel):
    platform: Literal["android", "ios", "web"]
    app_version: str | None = Field(default=None, max_length=32)
    locale: Literal["am", "en"] = "am"


class DeviceRegisterOut(BaseModel):
    user_id: str
    token: str
    credits: int


class MeOut(BaseModel):
    user_id: str
    plan: str
    has_pro: bool
    locale: str
    credits: int
    pro_until: datetime | None = None  # when Pro (no watermark) ends, while it is active


@router.post("/devices", response_model=DeviceRegisterOut, status_code=status.HTTP_201_CREATED)
def register_device(
    body: DeviceRegisterIn, request: Request, db: Session = Depends(get_db)
) -> DeviceRegisterOut:
    """Create an anonymous account for a fresh install and return its bearer token (shown once)."""
    settings = get_settings()
    ip = request.client.host if request.client else "unknown"
    if hit_rate_limit(get_redis(), f"devreg:{ip}", settings.device_registrations_per_ip_per_hour, 3600):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many new devices from this network")

    user = User(locale=body.locale)
    db.add(user)
    db.flush()
    token, token_hash = new_device_token()
    db.add(
        DeviceToken(
            user_id=user.id, token_hash=token_hash, platform=body.platform, app_version=body.app_version
        )
    )
    if settings.starter_credits:
        credits.grant(
            db, user.id, settings.starter_credits, reason="starter", idempotency_key=f"starter:{user.id}"
        )
    db.commit()
    return DeviceRegisterOut(user_id=str(user.id), token=token, credits=credits.get_balance(db, user.id))


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(current_user), db: Session = Depends(get_db)) -> MeOut:
    has_pro = user.has_pro(datetime.now(UTC))
    return MeOut(
        user_id=str(user.id),
        plan=user.plan.value,
        has_pro=has_pro,
        locale=user.locale,
        credits=credits.get_balance(db, user.id),
        pro_until=user.plan_expires_at if has_pro else None,
    )
