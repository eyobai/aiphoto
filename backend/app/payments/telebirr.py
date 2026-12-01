"""Telebirr (Ethio Telecom) direct integration: not built yet. Shown as "coming soon" in the app.

Telebirr payments already work today through Chapa's checkout page, which offers telebirr among its methods.
A direct integration would need a merchant agreement with Ethio Telecom (app id, short code, keys) first.
"""

from app.payments.base import CheckoutRequest, Outcome, ProviderUnavailable


class TelebirrProvider:
    name = "telebirr"
    test_mode = False

    def available(self) -> bool:
        return False

    def start(self, req: CheckoutRequest) -> str:
        raise ProviderUnavailable("Telebirr direct payments are not available yet", refused=True)

    def check(self, tx_ref: str, amount_minor: int, currency: str) -> Outcome:
        raise ProviderUnavailable("Telebirr direct payments are not available yet", refused=True)
