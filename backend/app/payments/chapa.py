"""Chapa (https://developer.chapa.co). Rules ported from the LeyuBid backend, where they were checked
against Chapa itself: amounts as decimal text, verify by tx_ref, credit only on an exact match, two
webhook signatures."""

import hashlib
import hmac
import re
from typing import Any

import httpx

from app.payments.base import CheckoutRequest, Outcome, PaymentError, ProviderUnavailable
from app.payments.money import decimal_to_minor, minor_to_decimal

FAILED_STATUSES = {"failed", "cancelled", "failed/cancelled", "reversed", "refunded"}


def is_test_key(secret_key: str) -> bool:
    """Test keys carry `_TEST` in their prefix: CHASECK_TEST-…"""
    return bool(re.match(r"^CHASECK_TEST", secret_key, re.IGNORECASE))


def judge(data: Any, *, tx_ref: str, amount_minor: int, currency: str, test_mode: bool) -> Outcome:
    """Decide from Chapa's verify answer whether this payment may be credited. Every field is untrusted: a
    successful payment of another amount, currency, reference or mode is a mismatch, not a purchase."""
    if not isinstance(data, dict) or not isinstance(data.get("status"), str):
        return Outcome("pending")
    status = data["status"].lower()
    if status in FAILED_STATUSES:
        return Outcome("failed", reason=f"Chapa reported the payment as {status}")
    if status != "success":
        return Outcome("pending")
    if data.get("tx_ref") != tx_ref:
        return Outcome("mismatch", reason="Chapa answered for another reference")
    paid_currency = data.get("currency")
    if not isinstance(paid_currency, str) or paid_currency.upper() != currency:
        return Outcome("mismatch", reason=f"paid in {paid_currency!r}, expected {currency}")
    paid = decimal_to_minor(data.get("amount"))
    if paid is None or paid != amount_minor:
        return Outcome("mismatch", reason=f"paid amount {data.get('amount')!r} is not the amount asked")
    mode = data.get("mode").lower() if isinstance(data.get("mode"), str) else None
    if mode != ("test" if test_mode else "live"):
        return Outcome("mismatch", reason=f"payment mode {data.get('mode')!r} does not match the key in use")
    reference = data.get("reference")
    return Outcome("paid", reference=reference if isinstance(reference, str) and reference else None)


def _hmac(secret: str, message: bytes) -> bytes:
    return hmac.new(secret.encode(), message, hashlib.sha256).digest()


def _matches(expected: bytes, given: object) -> bool:
    if not isinstance(given, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", given):
        return False
    return hmac.compare_digest(expected, bytes.fromhex(given))


def webhook_signature_valid(secret: str, raw_body: bytes, headers: dict[str, str]) -> bool:
    """`x-chapa-signature` = HMAC-SHA256(secret, body); `chapa-signature` = HMAC-SHA256(secret, secret).
    Either being right is enough (Chapa documents both)."""
    if not secret:
        return False
    h = {k.lower(): v for k, v in headers.items()}
    return _matches(_hmac(secret, raw_body), h.get("x-chapa-signature")) or _matches(
        _hmac(secret, secret.encode()), h.get("chapa-signature")
    )


def _describe(message: object) -> str:
    return (message if isinstance(message, str) else str(message))[:300]


class ChapaProvider:
    name = "chapa"

    def __init__(self, secret_key: str, base_url: str = "https://api.chapa.co", timeout: float = 20.0,
                 transport: httpx.BaseTransport | None = None) -> None:  # fmt: skip
        self._key = secret_key
        self.test_mode = is_test_key(secret_key)
        # Real Chapa checkout pages are https. Plain http is accepted only from a local stand-in
        # (an http base URL); production settings refuse a non-https CHAPA_BASE_URL.
        self._schemes = ("https://", "http://") if base_url.startswith("http://") else ("https://",)
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            timeout=timeout,
            transport=transport,
            headers={"Authorization": f"Bearer {secret_key}", "Accept": "application/json"},
            follow_redirects=False,
        )

    def available(self) -> bool:
        return bool(self._key)

    def _request(self, method: str, path: str, json: dict | None = None) -> tuple[int, dict]:
        try:
            r = self._http.request(method, path, json=json)
        except httpx.HTTPError as e:
            raise PaymentError(f"Chapa could not be reached: {type(e).__name__}") from e
        try:
            body = r.json()
        except ValueError:
            body = {}  # not JSON (an error page from a proxy): an answer without content
        return r.status_code, body if isinstance(body, dict) else {}

    def start(self, req: CheckoutRequest) -> str:
        if not self.available():
            raise ProviderUnavailable("Chapa is not configured", refused=True)
        status, body = self._request(
            "POST",
            "/v1/transaction/initialize",
            {
                "amount": minor_to_decimal(req.amount_minor),
                "currency": req.currency,
                "tx_ref": req.tx_ref,
                "return_url": req.return_url,
                "callback_url": req.callback_url,
                "customization": {"title": req.title[:16], "description": req.description[:50]},
            },
        )
        url = (body.get("data") or {}).get("checkout_url") if isinstance(body.get("data"), dict) else None
        if 200 <= status < 300 and isinstance(url, str) and url.startswith(self._schemes):
            return url
        raise PaymentError(
            f"Chapa did not open the payment: {_describe(body.get('message'))}", refused=status < 500
        )

    def check(self, tx_ref: str, amount_minor: int, currency: str) -> Outcome:
        status, body = self._request("GET", f"/v1/transaction/verify/{tx_ref}")
        if 200 <= status < 300 and isinstance(body.get("data"), dict):
            return judge(
                body["data"],
                tx_ref=tx_ref,
                amount_minor=amount_minor,
                currency=currency,
                test_mode=self.test_mode,
            )
        if status in (401, 403) and "mode mismatch" in _describe(body.get("message")).lower():
            return Outcome(
                "mismatch", reason="the payment was opened with a key of the other mode (test/live)"
            )
        if status in (401, 403) or status >= 500:
            raise PaymentError(f"Chapa could not verify the payment: {_describe(body.get('message'))}")
        return Outcome("pending")  # Chapa does not know the reference (yet)
