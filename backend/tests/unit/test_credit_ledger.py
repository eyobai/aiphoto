import threading
import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import get_session_factory
from app.models import CreditKind, CreditLedgerEntry, User
from app.services import credits

pytestmark = pytest.mark.db


def make_user(db: Session) -> User:
    user = User()
    db.add(user)
    db.commit()
    return user


def entries(db: Session, user: User) -> list[CreditLedgerEntry]:
    return list(
        db.scalars(
            select(CreditLedgerEntry)
            .where(CreditLedgerEntry.user_id == user.id)
            .order_by(CreditLedgerEntry.id)
        )
    )


def test_new_user_has_zero_balance(db: Session) -> None:
    assert credits.get_balance(db, make_user(db).id) == 0


def test_grant_and_spend_write_one_row_each_with_running_balance(db: Session) -> None:
    user = make_user(db)
    credits.grant(db, user.id, 5, reason="starter", idempotency_key="g1")
    credits.spend(db, user.id, 2, reason="ai_scene", idempotency_key="s1")
    db.commit()

    rows = entries(db, user)
    assert [(r.kind, r.delta, r.balance_after) for r in rows] == [
        (CreditKind.GRANT, 5, 5),
        (CreditKind.SPEND, -2, 3),
    ]
    assert credits.get_balance(db, user.id) == 3
    assert credits.check_consistency(db, user.id)


def test_spend_more_than_balance_raises_and_writes_nothing(db: Session) -> None:
    user = make_user(db)
    credits.grant(db, user.id, 1, reason="starter", idempotency_key="g1")
    db.commit()

    with pytest.raises(credits.InsufficientCredits) as exc:
        credits.spend(db, user.id, 2, reason="ai_scene", idempotency_key="s1")
    assert (exc.value.balance, exc.value.required) == (1, 2)
    db.rollback()
    assert len(entries(db, user)) == 1
    assert credits.get_balance(db, user.id) == 1


def test_same_idempotency_key_does_not_charge_twice(db: Session) -> None:
    user = make_user(db)
    credits.grant(db, user.id, 5, reason="starter", idempotency_key="g1")
    first = credits.spend(db, user.id, 1, reason="ai_scene", idempotency_key="job:abc")
    again = credits.spend(db, user.id, 1, reason="ai_scene", idempotency_key="job:abc")
    db.commit()

    assert again.id == first.id
    assert credits.get_balance(db, user.id) == 4


def test_reusing_idempotency_key_for_a_different_operation_is_rejected(db: Session) -> None:
    user = make_user(db)
    credits.grant(db, user.id, 5, reason="starter", idempotency_key="k")
    with pytest.raises(credits.IdempotencyConflict):
        credits.spend(db, user.id, 1, reason="ai_scene", idempotency_key="k")


def test_refund_restores_credits_once(db: Session) -> None:
    user = make_user(db)
    credits.grant(db, user.id, 3, reason="starter", idempotency_key="g1")
    spent = credits.spend(db, user.id, 2, reason="ai_scene", idempotency_key="s1")
    r1 = credits.refund(db, spent, reason="provider_failed")
    r2 = credits.refund(db, spent, reason="provider_failed")
    db.commit()

    assert r1.id == r2.id
    assert (r1.kind, r1.delta, r1.ref_type, r1.ref_id) == (CreditKind.REFUND, 2, "ledger", str(spent.id))
    assert credits.get_balance(db, user.id) == 3
    assert len(entries(db, user)) == 3
    assert credits.check_consistency(db, user.id)


def test_only_spends_can_be_refunded(db: Session) -> None:
    user = make_user(db)
    granted = credits.grant(db, user.id, 3, reason="starter", idempotency_key="g1")
    with pytest.raises(ValueError):
        credits.refund(db, granted, reason="nope")


def test_adjustment_cannot_go_below_zero(db: Session) -> None:
    user = make_user(db)
    credits.grant(db, user.id, 2, reason="starter", idempotency_key="g1")
    credits.adjust(db, user.id, -2, reason="abuse", idempotency_key="a1")
    with pytest.raises(credits.InsufficientCredits):
        credits.adjust(db, user.id, -1, reason="abuse", idempotency_key="a2")


@pytest.mark.parametrize("amount", [0, -1])
def test_amounts_must_be_positive(db: Session, amount: int) -> None:
    user = make_user(db)
    with pytest.raises(ValueError):
        credits.grant(db, user.id, amount, reason="x", idempotency_key="g")
    with pytest.raises(ValueError):
        credits.spend(db, user.id, amount, reason="x", idempotency_key="s")


def test_unknown_user_is_rejected(db: Session) -> None:
    with pytest.raises(credits.CreditError):
        credits.grant(db, uuid.uuid4(), 1, reason="x", idempotency_key="g")


@pytest.mark.parametrize(
    ("kind", "delta", "balance_after"),
    [("spend", 5, 5), ("grant", -1, 0), ("grant", 1, -1), ("grant", 0, 0)],
)
def test_database_constraints_reject_bad_rows(db: Session, kind: str, delta: int, balance_after: int) -> None:
    """Even code that bypasses the service cannot write an inconsistent row."""
    user = make_user(db)
    with pytest.raises(IntegrityError):
        db.execute(
            text(
                "INSERT INTO credit_ledger (user_id, kind, delta, balance_after, reason, idempotency_key) "
                "VALUES (:u, :k, :d, :b, 'raw', 'raw')"
            ),
            {"u": user.id, "k": kind, "d": delta, "b": balance_after},
        )
        db.flush()


def test_concurrent_spends_never_overdraw(db: Session) -> None:
    """10 parallel requests against a balance of 5: exactly 5 succeed."""
    user = make_user(db)
    credits.grant(db, user.id, 5, reason="starter", idempotency_key="g1")
    db.commit()

    results: list[str] = []
    lock = threading.Lock()
    barrier = threading.Barrier(10)

    def worker(i: int) -> None:
        session = get_session_factory()()
        try:
            barrier.wait()
            credits.spend(session, user.id, 1, reason="ai_scene", idempotency_key=f"s{i}")
            session.commit()
            outcome = "ok"
        except credits.InsufficientCredits:
            session.rollback()
            outcome = "insufficient"
        finally:
            session.close()
        with lock:
            results.append(outcome)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert results.count("ok") == 5
    assert results.count("insufficient") == 5
    db.expire_all()
    assert credits.get_balance(db, user.id) == 0
    assert credits.check_consistency(db, user.id)
