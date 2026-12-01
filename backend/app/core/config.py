from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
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


@lru_cache
def get_settings() -> Settings:
    return Settings()
