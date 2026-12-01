"""Buying credits. The only code that changes a payment's status or adds bought credits.

Credits are added only after the provider's own verify answer says the exact payment was made (amount,
currency, reference, mode). Webhooks, the return page and the background sweep all just trigger that same
check, and the ledger's idempotency key (`payment:<tx_ref>`) makes the top-up happen once, however many
of them arrive.
"""

import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import CreditKind, CreditPackage, Payment, PaymentEvent, PaymentStatus, Plan, User
from app.payments.base import CheckoutRequest, Outcome, PaymentError, PaymentProvider
from app.payments.chapa import webhook_signature_valid
from app.payments.registry import get_provider
from app.services import credits

log = logging.getLogger(__name__)

# Default packages (prices are placeholders: set real ones with PUT /api/v1/admin/credit-packages/{code}).
DEFAULT_PACKAGES = [
    {"code": "starter", "name": {"en": "Starter", "am": "መነሻ"}, "credits": 10, "pro_days": 0,
     "price_minor": 15000, "sort_order": 1},
    {"code": "shop", "name": {"en": "Shop", "am": "ሱቅ"}, "credits": 30, "pro_days": 0,
     "price_minor": 40000, "sort_order": 2},
    {"code": "pro_month", "name": {"en": "Pro month", "am": "ፕሮ ወር"}, "credits": 60, "pro_days": 30,
     "price_minor": 90000, "sort_order": 3},
]  # fmt: skip

MIN_RECHECK = timedelta(seconds=5)


class CheckoutError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def new_tx_ref() -> str:
    # Chapa accepts letters, digits, - and _; unguessable so a reference cannot be probed.
    return f"aip-{datetime.now(UTC):%Y%m%d}-{secrets.token_hex(10)}"


def seed_packages(db: Session, only_missing: bool = True) -> int:
    existing = set(db.scalars(select(CreditPackage.code)))
    n = 0
    for p in DEFAULT_PACKAGES:
        if only_missing and p["code"] in existing:
            continue
        db.merge(CreditPackage(currency="ETB", is_active=True, **p))
        n += 1
    db.flush()
    return n


def checkout(db: Session, user: User, package_code: str, provider_name: str, idempotency_key: str) -> Payment:
    """Open a payment (or return the one already opened with this key)."""
    existing = db.scalar(
        select(Payment).where(Payment.user_id == user.id, Payment.idempotency_key == idempotency_key)
    )
    if existing is not None:
        if existing.status == PaymentStatus.FAILED and not existing.checkout_url:
            # This key's payment could not be opened; a repeat of the same request gets the same answer.
            raise CheckoutError("provider_error", "the payment could not be opened, please try again")
        return existing
    pkg = db.get(CreditPackage, package_code)
    if pkg is None or not pkg.is_active:
        raise CheckoutError("unknown_package", "no such package")
    provider = get_provider(provider_name)
    if not provider.available():
        raise CheckoutError("provider_unavailable", f"{provider_name} payments are not available")
    s = get_settings()
    payment = Payment(
        user_id=user.id,
        provider=provider.name,
        tx_ref=new_tx_ref(),
        package_code=pkg.code,
        credits=pkg.credits,
        pro_days=pkg.pro_days,
        amount_minor=pkg.price_minor,
        currency=pkg.currency,
        test_mode=provider.test_mode,
        idempotency_key=idempotency_key,
    )
    db.add(payment)
    db.flush()
    try:
        payment.checkout_url = provider.start(
            CheckoutRequest(
                tx_ref=payment.tx_ref,
                amount_minor=payment.amount_minor,
                currency=payment.currency,
                title="AI Photo credits",
                description=f"{pkg.credits} credits"
                + (f" + {pkg.pro_days} days Pro" if pkg.pro_days else ""),
                return_url=f"{s.web_app_url.rstrip('/')}/payments/return?tx_ref={payment.tx_ref}",
                callback_url=f"{s.public_api_url.rstrip('/')}/api/v1/payments/{provider.name}/callback",
            )
        )
    except PaymentError as e:
        payment.status = PaymentStatus.FAILED
        payment.reason = str(e)[:500]
        db.commit()
        raise CheckoutError("provider_error", "the payment could not be opened, please try again") from e
    db.commit()
    return payment


def apply(db: Session, payment: Payment, outcome: Outcome) -> None:
    """Record what the provider said. Must be called with the payment row locked."""
    now = datetime.now(UTC)
    payment.last_checked_at = now
    payment.check_count += 1
    if payment.status != PaymentStatus.PENDING:
        return  # final states never change (a mismatch stays for a person to resolve)
    if outcome.state == "paid":
        credits.grant(
            db, payment.user_id, payment.credits, reason=f"purchase:{payment.package_code}",
            idempotency_key=f"payment:{payment.tx_ref}", kind=CreditKind.TOPUP,
            ref=credits.Ref("payment", payment.tx_ref),
        )  # fmt: skip
        if payment.pro_days:
            user = db.get(User, payment.user_id)
            assert user is not None
            start = (
                user.plan_expires_at
                if user.plan == Plan.PRO and user.plan_expires_at and user.plan_expires_at > now
                else now
            )
            user.plan = Plan.PRO
            user.plan_expires_at = start + timedelta(days=payment.pro_days)
        payment.status, payment.paid_at, payment.provider_reference = (
            PaymentStatus.PAID,
            now,
            outcome.reference,
        )
    elif outcome.state == "failed":
        payment.status, payment.reason = PaymentStatus.FAILED, outcome.reason
    elif outcome.state == "mismatch":
        payment.status, payment.reason = PaymentStatus.REVIEW, outcome.reason
        log.error("payment %s needs review: %s", payment.tx_ref, outcome.reason)
    elif payment.created_at < now - timedelta(hours=get_settings().payment_expiry_hours):
        payment.status, payment.reason = PaymentStatus.EXPIRED, "not paid in time"


def refresh(
    db: Session, tx_ref: str, *, force: bool = False, provider: PaymentProvider | None = None
) -> Payment | None:
    """Ask the provider about a pending payment and record the answer. Safe to call at any time."""
    payment = db.scalar(select(Payment).where(Payment.tx_ref == tx_ref).with_for_update())
    if payment is None:
        return None
    recently = payment.last_checked_at and datetime.now(UTC) - payment.last_checked_at < MIN_RECHECK
    if payment.status != PaymentStatus.PENDING or (recently and not force):
        db.commit()
        return payment
    p = provider or get_provider(payment.provider)
    try:
        outcome = p.check(payment.tx_ref, payment.amount_minor, payment.currency)
    except PaymentError as e:
        log.warning("could not check payment %s: %s", tx_ref, e)
        payment.last_checked_at = datetime.now(UTC)
        db.commit()
        return payment
    apply(db, payment, outcome)
    db.commit()
    return payment


def handle_chapa_webhook(db: Session, raw_body: bytes, headers: dict[str, str], body: object) -> bool:
    """Store the event; if correctly signed, check the payment it names. Returns: was the signature valid."""
    secret = get_settings().chapa_webhook_secret.get_secret_value()
    valid = webhook_signature_valid(secret, raw_body, headers)
    fields = body if isinstance(body, dict) else {}
    tx_ref = fields.get("tx_ref") or fields.get("trx_ref")
    db.add(PaymentEvent(provider="chapa", tx_ref=str(tx_ref)[:64] if tx_ref else None, signature_valid=valid,
                        payload={k: fields[k] for k in list(fields)[:50]}))  # fmt: skip
    db.commit()
    if valid and isinstance(tx_ref, str):
        refresh(db, tx_ref, force=True)
    return valid


def sweep(db: Session, limit: int = 200) -> dict[str, int]:
    """Check pending payments (sellers who closed the page before returning) and expire old ones."""
    cutoff = datetime.now(UTC) - timedelta(minutes=1)
    refs = list(
        db.scalars(
            select(Payment.tx_ref)
            .where(Payment.status == PaymentStatus.PENDING, Payment.created_at < cutoff)
            .order_by(Payment.created_at)
            .limit(limit)
        )
    )
    counts: dict[str, int] = {}
    for ref in refs:
        p = refresh(db, ref, force=True)
        if p is not None:
            counts[p.status.value] = counts.get(p.status.value, 0) + 1
    return counts


def user_payment(db: Session, user_id: uuid.UUID, tx_ref: str) -> Payment | None:
    p = db.scalar(select(Payment).where(Payment.tx_ref == tx_ref))
    return p if p is not None and p.user_id == user_id else None
