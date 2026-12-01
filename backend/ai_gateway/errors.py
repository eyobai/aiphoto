class GatewayError(Exception):
    """Base class. `code` is stable and safe to show to the app."""

    code = "ai_error"


class ProviderError(GatewayError):
    """One provider failed. The gateway catches this and tries the next one."""

    code = "provider_error"

    def __init__(self, provider: str, message: str) -> None:
        super().__init__(f"{provider}: {message}")
        self.provider = provider


class ProviderTimeout(ProviderError):
    code = "provider_timeout"


class ContentRejected(ProviderError):
    """The provider's safety filter refused the prompt or the output."""

    code = "content_rejected"


class NotConfigured(ProviderError):
    """Missing API key or model setting."""

    code = "not_configured"


class AllProvidersFailed(GatewayError):
    code = "all_providers_failed"

    def __init__(self, errors: list[ProviderError]) -> None:
        super().__init__("; ".join(str(e) for e in errors) or "no providers configured")
        self.errors = errors

    @property
    def all_rejected(self) -> bool:
        return bool(self.errors) and all(isinstance(e, ContentRejected) for e in self.errors)


class RateLimited(GatewayError):
    code = "rate_limited"

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(f"rate limited, retry in {retry_after_seconds}s")
        self.retry_after_seconds = retry_after_seconds


class NotEnoughCredits(GatewayError):
    code = "insufficient_credits"

    def __init__(self, balance: int, required: int) -> None:
        super().__init__(f"balance {balance} < required {required}")
        self.balance = balance
        self.required = required


class InvalidInput(GatewayError):
    code = "invalid_input"
