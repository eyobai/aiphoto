from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration comes from the environment (see .env.example). No secrets in code."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    database_url: str = "postgresql+psycopg://aiphoto:aiphoto@localhost:5432/aiphoto"
    redis_url: str = "redis://localhost:6379/0"

    # S3-compatible storage (MinIO locally)
    s3_endpoint_url: str | None = "http://localhost:9000"
    # Public base URL that phones use to reach presigned URLs; differs from the
    # internal endpoint inside docker-compose.
    s3_public_endpoint_url: str | None = None
    s3_region: str = "us-east-1"
    s3_access_key: SecretStr = SecretStr("")
    s3_secret_key: SecretStr = SecretStr("")
    s3_bucket: str = "aiphoto"
    presign_ttl_seconds: int = 900

    # Browser origins allowed to call the API (the web app). Comma-separated.
    cors_origins: str = "http://localhost:5173"

    # Admin token for template management (no staff accounts in the MVP)
    admin_token: SecretStr = SecretStr("")

    # Payments. "none" until a provider is configured; Chapa test keys (CHASECK_TEST-…) never move real money.
    payment_provider: Literal["none", "chapa"] = "none"
    chapa_secret_key: SecretStr = SecretStr("")
    chapa_webhook_secret: SecretStr = SecretStr("")  # the "secret hash" from Chapa's dashboard (webhooks)
    chapa_base_url: str = "https://api.chapa.co"
    chapa_timeout_seconds: float = 20.0
    public_api_url: str = "http://localhost:8000"  # Chapa calls back here
    web_app_url: str = "http://localhost:5173"  # sellers return here after paying
    payment_expiry_hours: int = 24

    # Credits
    starter_credits: int = Field(default=3, ge=0)
    credits_per_ai_scene: int = Field(default=1, ge=1)

    # Anonymous device registration: max new devices per IP per hour
    device_registrations_per_ip_per_hour: int = 10

    # AI providers (used from step 2)
    gemini_api_key: SecretStr = SecretStr("")
    gemini_image_model: str = "gemini-nano-banana-2.1"
    gemini_text_model: str = "gemini-3.5-flash-lite"  # video director
    gemini_tts_model: str = "gemini-3.8-flash-lite-tts"  # voice-overs (Amharic and English)
    fal_key: SecretStr = SecretStr("")
    fal_kontext_endpoint: str = "fal-ai/flux-pro/kontext/text-to-image"
    replicate_api_token: SecretStr = SecretStr("")
    replicate_birefnet_version: str = ""
    ai_provider_timeout_seconds: float = 60.0
    ai_scene_rate_limit_per_hour: int = 30
    ai_cutout_rate_limit_per_hour: int = 60
    ai_use_mock_providers: bool = True
    # Production refuses mock AI providers unless this is set (e.g. a staging server without AI keys).
    allow_mock_ai_in_production: bool = False

    @model_validator(mode="after")
    def _production_checks(self) -> "Settings":
        """Refuse to start in production with settings that are unsafe or would silently not work."""
        if self.env != "production":
            return self
        problems = []
        if len(self.admin_token.get_secret_value()) < 24:
            problems.append("ADMIN_TOKEN must be at least 24 characters (openssl rand -hex 24)")
        if not self.s3_access_key.get_secret_value() or not self.s3_secret_key.get_secret_value():
            problems.append("S3_ACCESS_KEY and S3_SECRET_KEY are required")
        if not self.s3_endpoint_url or not self.s3_endpoint_url.startswith("https://"):
            problems.append("S3_ENDPOINT_URL must be an https:// address (e.g. Cloudflare R2)")
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        if not origins or any(not o.startswith("https://") for o in origins):
            problems.append("CORS_ORIGINS must list the site's https:// addresses")
        if self.ai_use_mock_providers and not self.allow_mock_ai_in_production:
            problems.append(
                "AI_USE_MOCK_PROVIDERS=true in production (set ALLOW_MOCK_AI_IN_PRODUCTION=true on staging)"
            )
        if not self.ai_use_mock_providers and not self.gemini_api_key.get_secret_value():
            problems.append("GEMINI_API_KEY is required for AI scenes, the video director and voice-overs")
        if self.payment_provider == "chapa":
            if not self.chapa_base_url.startswith("https://"):
                problems.append("CHAPA_BASE_URL must be an https:// address")
            if not self.chapa_secret_key.get_secret_value().startswith("CHASECK"):
                problems.append("CHAPA_SECRET_KEY must be a Chapa secret key (CHASECK-… or CHASECK_TEST-…)")
            if not (self.public_api_url.startswith("https://") and self.web_app_url.startswith("https://")):
                problems.append(
                    "PUBLIC_API_URL and WEB_APP_URL must be https:// addresses when payments are on"
                )
        if "aiphoto:aiphoto@" in self.database_url:
            problems.append("DATABASE_URL uses the development password")
        if problems:
            raise ValueError("unsafe production settings:\n  - " + "\n  - ".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
