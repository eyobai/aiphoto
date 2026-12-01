from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import current_user
from app.models import CreditLedgerEntry, User
from app.services import credits

router = APIRouter(tags=["credits"])


class LedgerEntryOut(BaseModel):
    id: int
    kind: str
    delta: int
    balance_after: int
    reason: str
    created_at: datetime


class CreditsOut(BaseModel):
    balance: int
    entries: list[LedgerEntryOut]
    next_before_id: int | None


@router.get("/credits", response_model=CreditsOut)
def get_credits(
    before_id: int | None = Query(default=None, description="Page cursor: entries older than this id"),
    limit: int = Query(default=20, ge=1, le=100),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> CreditsOut:
    q = select(CreditLedgerEntry).where(CreditLedgerEntry.user_id == user.id)
    if before_id is not None:
        q = q.where(CreditLedgerEntry.id < before_id)
    rows = list(db.scalars(q.order_by(CreditLedgerEntry.id.desc()).limit(limit + 1)))
    has_more = len(rows) > limit
    rows = rows[:limit]
    return CreditsOut(
        balance=credits.get_balance(db, user.id),
        entries=[
            LedgerEntryOut(
                id=r.id,
                kind=r.kind.value,
                delta=r.delta,
                balance_after=r.balance_after,
                reason=r.reason,
                created_at=r.created_at,
            )
            for r in rows
        ],
        next_before_id=rows[-1].id if has_more else None,
    )
