import enum
import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models._base import created_at_col, str_enum, uuid_pk


class AssetKind(enum.StrEnum):
    ORIGINAL = "original"  # photo as uploaded (compressed on the phone)
    CUTOUT = "cutout"  # product with alpha (RGBA WebP/PNG)
    MASK = "mask"  # single-channel alpha mask
    BACKGROUND = "background"  # AI-generated or uploaded background
    LOGO = "logo"
    EXPORT = "export"  # final rendered image or video
    AUDIO = "audio"  # AI voice-over
    THUMBNAIL = "thumbnail"


class AssetStatus(enum.StrEnum):
    PENDING = "pending"  # upload URL issued, bytes not confirmed yet
    READY = "ready"


class Asset(Base):
    """A file in object storage. Rows are never shared between users."""

    __tablename__ = "assets"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )  # NULL = system asset (template previews, AI cache shared across users)
    kind: Mapped[AssetKind] = mapped_column(str_enum(AssetKind), nullable=False)
    status: Mapped[AssetStatus] = mapped_column(
        str_enum(AssetStatus), default=AssetStatus.PENDING, nullable=False
    )
    storage_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    content_type: Mapped[str] = mapped_column(String(64), nullable=False)
    sha256: Mapped[str | None] = mapped_column(String(64), index=True)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = created_at_col()
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
