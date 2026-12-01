from functools import lru_cache

from app.core.config import get_settings
from app.payments.base import PaymentProvider, ProviderUnavailable
from app.payments.chapa import ChapaProvider
from app.payments.telebirr import TelebirrProvider


@lru_cache
def providers() -> dict[str, PaymentProvider]:
    s = get_settings()
    out: dict[str, PaymentProvider] = {"telebirr": TelebirrProvider()}
    key = s.chapa_secret_key.get_secret_value() if s.payment_provider == "chapa" else ""
    out["chapa"] = ChapaProvider(key, s.chapa_base_url, s.chapa_timeout_seconds)
    return out


def get_provider(name: str) -> PaymentProvider:
    p = providers().get(name)
    if p is None:
        raise ProviderUnavailable(f"unknown payment provider {name!r}", refused=True)
    return p
