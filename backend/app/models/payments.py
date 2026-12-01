import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Identity, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models._base import created_at_col, str_enum, updated_at_col, uuid_pk


class CreditPackage(Base):
    """What a seller can buy: credits, optionally with days of Pro (no watermark). Prices in ETB santim."""

    __tablename__ = "credit_packages"

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[dict[str, str]] = mapped_column(JSONB, nullable=False)  # {"en": …, "am": …}
    credits: Mapped[int] = mapped_column(Integer, nullable=False)
    pro_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    price_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)  # ETB × 100
    currency: Mapped[str] = mapped_column(String(3), default="ETB", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = updated_at_col()


class PaymentStatus(enum.StrEnum):
    PENDING = "pending"  # checkout opened, not confirmed yet
    PAID = "paid"  # confirmed with the provider; credits added
    FAILED = "failed"  # the provider says failed/cancelled
    REVIEW = (
        "review"  # the provider reports a payment that does not match: a person must look, never credited
    )
    EXPIRED = "expired"  # never paid within the time allowed


class Payment(Base):
    """One purchase attempt. The amount, credits and Pro days are copied from the package at checkout, so a
    later price change never changes what this payment buys."""

    __tablename__ = "payments"
    __table_args__ = (
        Index("ix_payments_user_created", "user_id", "created_at"),
        Index("ix_payments_status_created", "status", "created_at"),
        Index("uq_payments_user_idempotency", "user_id", "idempotency_key", unique=True),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    tx_ref: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    package_code: Mapped[str] = mapped_column(String(32), nullable=False)
    credits: Mapped[int] = mapped_column(Integer, nullable=False)
    pro_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[PaymentStatus] = mapped_column(
        str_enum(PaymentStatus), default=PaymentStatus.PENDING, nullable=False
    )
    test_mode: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    checkout_url: Mapped[str | None] = mapped_column(Text)
    provider_reference: Mapped[str | None] = mapped_column(String(128))
    reason: Mapped[str | None] = mapped_column(Text)  # why failed / why in review
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    check_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()


class PaymentEvent(Base):
    """Every webhook as received (signature valid or not), for audits and disputes."""

    __tablename__ = "payment_events"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    tx_ref: Mapped[str | None] = mapped_column(String(64), index=True)
    signature_valid: Mapped[bool] = mapped_column(Boolean, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    received_at: Mapped[datetime] = created_at_col()
