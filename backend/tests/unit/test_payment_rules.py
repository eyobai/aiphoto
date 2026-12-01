import hashlib
import hmac

import pytest

from app.payments.chapa import is_test_key, judge, webhook_signature_valid
from app.payments.money import decimal_to_minor, minor_to_decimal


@pytest.mark.parametrize(
    ("value", "minor"),
    [(400, 40000), ("400", 40000), ("400.00", 40000), ("12.5", 1250), ("0.01", 1), ("125.500", 12550)],
)
def test_decimal_to_minor(value, minor) -> None:
    assert decimal_to_minor(value) == minor


@pytest.mark.parametrize("bad", ["", "abc", "-5", "1.005", "1e3", None, True, "1,000", "12.345"])
def test_decimal_to_minor_rejects(bad) -> None:
    assert decimal_to_minor(bad) is None


@pytest.mark.parametrize(("minor", "text"), [(15000, "150.00"), (5, "0.05"), (0, "0.00"), (12550, "125.50")])
def test_minor_to_decimal(minor: int, text: str) -> None:
    assert minor_to_decimal(minor) == text


EXPECT = {"tx_ref": "aip-1", "amount_minor": 15000, "currency": "ETB", "test_mode": True}
PAID = {
    "status": "success",
    "tx_ref": "aip-1",
    "amount": "150.00",
    "currency": "ETB",
    "mode": "test",
    "reference": "APabc",
}


def test_judge_paid() -> None:
    out = judge(PAID, **EXPECT)
    assert (out.state, out.reference) == ("paid", "APabc")


@pytest.mark.parametrize(
    ("change", "state"),
    [
        ({"status": "pending"}, "pending"),
        ({"status": "failed/cancelled"}, "failed"),
        ({"status": "Refunded"}, "failed"),
        ({"amount": "149.99"}, "mismatch"),
        ({"amount": "1500"}, "mismatch"),
        ({"currency": "USD"}, "mismatch"),
        ({"tx_ref": "aip-2"}, "mismatch"),
        ({"mode": "live"}, "mismatch"),
        ({"mode": None}, "mismatch"),
    ],
)
def test_judge_only_exact_payments_are_paid(change: dict, state: str) -> None:
    assert judge({**PAID, **change}, **EXPECT).state == state


@pytest.mark.parametrize("data", [None, [], {}, {"status": 1}])
def test_judge_garbage_is_pending(data) -> None:
    assert judge(data, **EXPECT).state == "pending"


def test_webhook_signatures() -> None:
    secret, body = "hash-from-dashboard", b'{"tx_ref":"aip-1","status":"success"}'
    body_sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    secret_sig = hmac.new(secret.encode(), secret.encode(), hashlib.sha256).hexdigest()
    assert webhook_signature_valid(secret, body, {"x-chapa-signature": body_sig})
    assert webhook_signature_valid(secret, body, {"Chapa-Signature": secret_sig})
    assert not webhook_signature_valid(secret, body + b" ", {"x-chapa-signature": body_sig})
    assert not webhook_signature_valid(secret, body, {"x-chapa-signature": "zz" * 32})
    assert not webhook_signature_valid(secret, body, {})
    assert not webhook_signature_valid("", body, {"x-chapa-signature": body_sig})


def test_test_keys() -> None:
    assert is_test_key("CHASECK_TEST-abc") and not is_test_key("CHASECK-abc")
