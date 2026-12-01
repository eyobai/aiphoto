import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.models._base import created_at_col, str_enum, updated_at_col, uuid_pk


class Plan(enum.StrEnum):
    FREE = "free"
    PRO = "pro"


class User(Base):
    """An account. In the MVP every account is anonymous and tied to the device(s) it was created on.

    A phone number can be attached later (sign-in step) without changing any foreign keys.
    """

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = uuid_pk()
    plan: Mapped[Plan] = mapped_column(str_enum(Plan), default=Plan.FREE, nullable=False)
    plan_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locale: Mapped[str] = mapped_column(String(8), default="am", nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20), unique=True)
    is_blocked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = created_at_col()

    devices: Mapped[list["DeviceToken"]] = relationship(back_populates="user")

    def has_pro(self, now: datetime) -> bool:
        return self.plan == Plan.PRO and (self.plan_expires_at is None or self.plan_expires_at > now)


class DeviceToken(Base):
    """A long-lived bearer token for one app install. Only the SHA-256 of the token is stored."""

    __tablename__ = "device_tokens"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    platform: Mapped[str] = mapped_column(String(16), nullable=False)
    app_version: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = created_at_col()
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(back_populates="devices")


class BrandKit(Base):
    __tablename__ = "brand_kits"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    shop_name: Mapped[str | None] = mapped_column(String(80))
    logo_asset_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("assets.id", ondelete="SET NULL"))
    # ["#RRGGBB", ...] — primary first
    colors: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    telegram_handle: Mapped[str | None] = mapped_column(String(64))
    phone: Mapped[str | None] = mapped_column(String(20))
    font_family: Mapped[str | None] = mapped_column(String(64))
    auto_apply: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = updated_at_col()
