"""Buying credits (Chapa first; Telebirr direct is a stub). Prices in ETB."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.redis import get_redis, hit_rate_limit
from app.core.security import current_user, require_admin
from app.models import CreditPackage, Payment, PaymentStatus, User
from app.payments.registry import providers
from app.services import payments as svc

router = APIRouter(tags=["payments"])


class PackageOut(BaseModel):
    code: str
    name: dict[str, str]
    credits: int
    pro_days: int
    price_minor: int  # ETB × 100
    currency: str


class ProviderOut(BaseModel):
    name: str
    available: bool
    test_mode: bool


class PackagesOut(BaseModel):
    packages: list[PackageOut]
    providers: list[ProviderOut]


class CheckoutIn(BaseModel):
    package: str = Field(max_length=32)
    provider: Literal["chapa", "telebirr"] = "chapa"


class PaymentOut(BaseModel):
    tx_ref: str
    status: str
    provider: str
    package: str
    credits: int
    pro_days: int
    amount_minor: int
    currency: str
    test_mode: bool
    checkout_url: str | None
    created_at: datetime
    paid_at: datetime | None


def payment_out(p: Payment) -> PaymentOut:
    return PaymentOut(
        tx_ref=p.tx_ref, status=p.status.value, provider=p.provider, package=p.package_code,
        credits=p.credits,
        pro_days=p.pro_days, amount_minor=p.amount_minor, currency=p.currency, test_mode=p.test_mode,
        checkout_url=p.checkout_url if p.status == PaymentStatus.PENDING else None, created_at=p.created_at,
        paid_at=p.paid_at,
    )  # fmt: skip


def package_out(p: CreditPackage) -> PackageOut:
    return PackageOut(
        code=p.code,
        name=p.name,
        credits=p.credits,
        pro_days=p.pro_days,
        price_minor=p.price_minor,
        currency=p.currency,
    )


@router.get("/credit-packages", response_model=PackagesOut)
def list_packages(db: Session = Depends(get_db)) -> PackagesOut:
    rows = db.scalars(
        select(CreditPackage).where(CreditPackage.is_active.is_(True)).order_by(CreditPackage.sort_order)
    )
    return PackagesOut(
        packages=[package_out(p) for p in rows],
        providers=[
            ProviderOut(name=p.name, available=p.available(), test_mode=p.test_mode)
            for p in providers().values()
        ],
    )


@router.post("/payments/checkout", response_model=PaymentOut, status_code=status.HTTP_201_CREATED)
def checkout(
    body: CheckoutIn,
    idempotency_key: str | None = Header(default=None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> PaymentOut:
    """Open a payment and get the provider's checkout address to send the seller to."""
    if not idempotency_key or len(idempotency_key) > 128:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Idempotency-Key header (max 128 chars) is required")
    if hit_rate_limit(get_redis(), f"checkout:{user.id}", 20, 3600):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, {"code": "rate_limited"})
    try:
        payment = svc.checkout(db, user, body.package, body.provider, idempotency_key)
    except svc.CheckoutError as e:
        code = (
            status.HTTP_404_NOT_FOUND if e.code == "unknown_package" else status.HTTP_503_SERVICE_UNAVAILABLE
        )
        if e.code == "provider_unavailable":
            code = status.HTTP_409_CONFLICT
        raise HTTPException(code, {"code": e.code}) from e
    return payment_out(payment)


@router.get("/payments", response_model=list[PaymentOut])
def my_payments(
    limit: int = Query(default=20, ge=1, le=100),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[PaymentOut]:
    rows = db.scalars(
        select(Payment).where(Payment.user_id == user.id).order_by(Payment.created_at.desc()).limit(limit)
    )
    return [payment_out(p) for p in rows]


@router.get("/payments/{tx_ref}", response_model=PaymentOut)
def get_payment(tx_ref: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> PaymentOut:
    """The return page polls this: a pending payment is checked with the provider (at most every 5 s)."""
    if svc.user_payment(db, user.id, tx_ref) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "payment not found")
    payment = svc.refresh(db, tx_ref)
    assert payment is not None
    return payment_out(payment)


@router.api_route("/payments/chapa/callback", methods=["GET", "POST"], include_in_schema=False)
def chapa_callback(
    trx_ref: str | None = None, tx_ref: str | None = None, db: Session = Depends(get_db)
) -> dict:
    """Chapa calls this when a payment completes. It is only a hint: the payment is verified with Chapa."""
    ref = trx_ref or tx_ref
    if ref:
        svc.refresh(db, ref, force=True)
    return {"received": True}


@router.post("/payments/chapa/webhook", include_in_schema=False)
async def chapa_webhook(request: Request, db: Session = Depends(get_db)) -> dict:
    raw = await request.body()
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not svc.handle_chapa_webhook(db, raw, dict(request.headers), body):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, {"code": "webhook_signature_invalid"})
    return {"received": True}


# --------------------------------------------------------------------------------- admin


class PackageIn(BaseModel):
    name: dict[str, str]
    credits: int = Field(ge=1, le=10_000)
    pro_days: int = Field(default=0, ge=0, le=366)
    price_minor: int = Field(ge=100, le=100_000_000)  # 1 to 1,000,000 birr
    is_active: bool = True
    sort_order: int = 0


@router.put("/admin/credit-packages/{code}", response_model=PackageOut, dependencies=[Depends(require_admin)])
def put_package(code: str, body: PackageIn, db: Session = Depends(get_db)) -> PackageOut:
    """Create or change a package. Payments already opened keep the price they were opened with."""
    if not body.name.get("en") or not body.name.get("am"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "name needs en and am")
    pkg = db.get(CreditPackage, code) or CreditPackage(code=code, currency="ETB")
    for k, v in body.model_dump().items():
        setattr(pkg, k, v)
    db.add(pkg)
    db.commit()
    return package_out(pkg)


class AdminPaymentOut(PaymentOut):
    user_id: str
    reason: str | None
    provider_reference: str | None


@router.get("/admin/payments", response_model=list[AdminPaymentOut], dependencies=[Depends(require_admin)])
def admin_payments(
    status_filter: Literal["pending", "paid", "failed", "review", "expired"] | None = Query(
        default=None, alias="status"
    ),
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[AdminPaymentOut]:
    """`?status=review`: reported as paid but not as asked. These are never credited automatically."""
    q = select(Payment).order_by(Payment.created_at.desc()).limit(limit)
    if status_filter:
        q = q.where(Payment.status == PaymentStatus(status_filter))
    return [
        AdminPaymentOut(
            **payment_out(p).model_dump(),
            user_id=str(p.user_id),
            reason=p.reason,
            provider_reference=p.provider_reference,
        )
        for p in db.scalars(q)
    ]
