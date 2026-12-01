import enum
import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Identity, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models._base import created_at_col, str_enum


class CreditKind(enum.StrEnum):
    GRANT = "grant"  # free credits (starter, promo, admin gift)
    TOPUP = "topup"  # bought credits (payments come later)
    SPEND = "spend"
    REFUND = "refund"  # spend reversed, e.g. AI call failed on every provider
    ADJUSTMENT = "adjustment"  # manual correction by staff


class CreditLedgerEntry(Base):
    """Append-only credit ledger. A user's balance is the sum of their rows.

    `balance_after` is the running balance written under a per-user row lock, so the latest row
    gives the balance without summing; the CHECK makes overspending impossible at the DB level.
    Rows are never updated or deleted: corrections are new rows.
    """

    __tablename__ = "credit_ledger"
    __table_args__ = (
        CheckConstraint("delta <> 0", name="delta_not_zero"),
        CheckConstraint("balance_after >= 0", name="balance_not_negative"),
        CheckConstraint(
            "(kind IN ('spend') AND delta < 0) OR (kind IN ('grant','topup','refund') AND delta > 0) "
            "OR kind = 'adjustment'",
            name="sign_matches_kind",
        ),
        Index("uq_credit_ledger_user_idempotency", "user_id", "idempotency_key", unique=True),
        Index("ix_credit_ledger_user_id_desc", "user_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    kind: Mapped[CreditKind] = mapped_column(str_enum(CreditKind), nullable=False)
    delta: Mapped[int] = mapped_column(Integer, nullable=False)
    balance_after: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(64), nullable=False)
    # What the entry is about, e.g. ("job", <job id>) or ("ledger", <spend id>) for a refund
    ref_type: Mapped[str | None] = mapped_column(String(32))
    ref_id: Mapped[str | None] = mapped_column(String(64))
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = created_at_col()
