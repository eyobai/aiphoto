"""Payment providers behind one interface. Only the provider modules talk to payment companies."""

from dataclasses import dataclass
from typing import Literal, Protocol


class PaymentError(Exception):
    """The provider could not be reached or refused. `refused`: the provider itself said no (do not retry)."""

    def __init__(self, message: str, refused: bool = False) -> None:
        super().__init__(message)
        self.refused = refused


class ProviderUnavailable(PaymentError):
    pass


@dataclass(frozen=True)
class Outcome:
    state: Literal["paid", "failed", "pending", "mismatch"]
    reference: str | None = None
    reason: str | None = None


@dataclass(frozen=True)
class CheckoutRequest:
    tx_ref: str
    amount_minor: int
    currency: str
    title: str
    description: str
    return_url: str
    callback_url: str


class PaymentProvider(Protocol):
    name: str
    test_mode: bool

    def available(self) -> bool: ...

    def start(self, req: CheckoutRequest) -> str:
        """Open the payment; returns the address to send the payer to."""
        ...

    def check(self, tx_ref: str, amount_minor: int, currency: str) -> Outcome:
        """Ask the provider what happened. Only "paid" may ever lead to credits."""
        ...
