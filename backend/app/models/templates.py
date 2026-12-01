import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, Integer, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models._base import created_at_col, updated_at_col, uuid_pk

# Every insert/update takes the next value, so the app can ask "what changed since revision N".
template_revision_seq = Sequence("template_revision_seq", metadata=Base.metadata)


class Template(Base):
    __tablename__ = "templates"

    id: Mapped[uuid.UUID] = uuid_pk()
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    # {"en": "...", "am": "..."}
    name: Mapped[dict[str, str]] = mapped_column(JSONB, nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    document: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    preview_storage_key: Mapped[str | None] = mapped_column(String(255))
    # AI scene preset that suits the template (offered in the app, generated only if the seller asks).
    suggested_scene: Mapped[str | None] = mapped_column(String(64))
    is_premium: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    revision: Mapped[int] = mapped_column(
        BigInteger,
        template_revision_seq,
        server_default=template_revision_seq.next_value(),
        nullable=False,
        index=True,
    )
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()
