"""Credit ledger. The only module that writes `credit_ledger`.

All functions run inside the caller's transaction and only flush; the caller commits. Each write
first locks the user's row (`SELECT ... FOR UPDATE`), so concurrent spends for one user are
serialised and `balance_after` is always the true running total. Every write carries an
idempotency key: repeating a call with the same key returns the original entry instead of
charging twice.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import CreditKind, CreditLedgerEntry, User


class CreditError(Exception):
    pass


class InsufficientCredits(CreditError):
    def __init__(self, balance: int, required: int) -> None:
        super().__init__(f"balance {balance} < required {required}")
        self.balance = balance
        self.required = required


class IdempotencyConflict(CreditError):
    """The idempotency key was already used for a different operation."""


@dataclass(frozen=True)
class Ref:
    type: str
    id: str


def get_balance(db: Session, user_id: uuid.UUID) -> int:
    latest = db.scalar(
        select(CreditLedgerEntry.balance_after)
        .where(CreditLedgerEntry.user_id == user_id)
        .order_by(CreditLedgerEntry.id.desc())
        .limit(1)
    )
    return latest or 0


def grant(
    db: Session,
    user_id: uuid.UUID,
    amount: int,
    *,
    reason: str,
    idempotency_key: str,
    kind: CreditKind = CreditKind.GRANT,
    ref: Ref | None = None,
) -> CreditLedgerEntry:
    if amount <= 0:
        raise ValueError("amount must be positive")
    if kind not in (CreditKind.GRANT, CreditKind.TOPUP):
        raise ValueError("grant() only writes grant or topup entries")
    return _append(db, user_id, kind, amount, reason=reason, idempotency_key=idempotency_key, ref=ref)


def spend(
    db: Session,
    user_id: uuid.UUID,
    amount: int,
    *,
    reason: str,
    idempotency_key: str,
    ref: Ref | None = None,
) -> CreditLedgerEntry:
    """Take credits. Raises InsufficientCredits without writing anything if the balance is too low."""
    if amount <= 0:
        raise ValueError("amount must be positive")
    return _append(
        db, user_id, CreditKind.SPEND, -amount, reason=reason, idempotency_key=idempotency_key, ref=ref
    )


def refund(db: Session, spend_entry: CreditLedgerEntry, *, reason: str) -> CreditLedgerEntry:
    """Give back a spend in full. Refunding the same spend twice returns the first refund."""
    if spend_entry.kind != CreditKind.SPEND:
        raise ValueError("only spend entries can be refunded")
    return _append(
        db,
        spend_entry.user_id,
        CreditKind.REFUND,
        -spend_entry.delta,
        reason=reason,
        idempotency_key=f"refund:{spend_entry.id}",
        ref=Ref("ledger", str(spend_entry.id)),
    )


def adjust(
    db: Session, user_id: uuid.UUID, delta: int, *, reason: str, idempotency_key: str
) -> CreditLedgerEntry:
    """Manual correction (either sign). Cannot take the balance below zero."""
    if delta == 0:
        raise ValueError("delta must not be zero")
    return _append(db, user_id, CreditKind.ADJUSTMENT, delta, reason=reason, idempotency_key=idempotency_key)


def check_consistency(db: Session, user_id: uuid.UUID) -> bool:
    """True if the sum of all deltas equals the latest running balance (used by tests and ops)."""
    total = db.scalar(
        select(func.coalesce(func.sum(CreditLedgerEntry.delta), 0)).where(
            CreditLedgerEntry.user_id == user_id
        )
    )
    return int(total) == get_balance(db, user_id)


def _append(
    db: Session,
    user_id: uuid.UUID,
    kind: CreditKind,
    delta: int,
    *,
    reason: str,
    idempotency_key: str,
    ref: Ref | None = None,
) -> CreditLedgerEntry:
    # Serialise all ledger writes for this user.
    locked = db.scalar(select(User.id).where(User.id == user_id).with_for_update())
    if locked is None:
        raise CreditError(f"user {user_id} not found")

    existing = db.scalar(
        select(CreditLedgerEntry).where(
            CreditLedgerEntry.user_id == user_id, CreditLedgerEntry.idempotency_key == idempotency_key
        )
    )
    if existing is not None:
        if existing.kind != kind or existing.delta != delta:
            raise IdempotencyConflict(idempotency_key)
        return existing

    balance = get_balance(db, user_id)
    new_balance = balance + delta
    if new_balance < 0:
        raise InsufficientCredits(balance=balance, required=-delta)

    entry = CreditLedgerEntry(
        user_id=user_id,
        kind=kind,
        delta=delta,
        balance_after=new_balance,
        reason=reason,
        ref_type=ref.type if ref else None,
        ref_id=ref.id if ref else None,
        idempotency_key=idempotency_key,
    )
    db.add(entry)
    db.flush()
    return entry


def is_refunded(db: Session, user_id: uuid.UUID, spend_idempotency_key: str) -> bool:
    """True if a spend with this key exists and has been refunded."""
    spend_id = db.scalar(
        select(CreditLedgerEntry.id).where(
            CreditLedgerEntry.user_id == user_id,
            CreditLedgerEntry.idempotency_key == spend_idempotency_key,
            CreditLedgerEntry.kind == CreditKind.SPEND,
        )
    )
    if spend_id is None:
        return False
    return (
        db.scalar(
            select(CreditLedgerEntry.id).where(
                CreditLedgerEntry.user_id == user_id,
                CreditLedgerEntry.idempotency_key == f"refund:{spend_id}",
            )
        )
        is not None
    )
