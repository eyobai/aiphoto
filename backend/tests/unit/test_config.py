import pytest
from pydantic import ValidationError

from app.core.config import Settings

GOOD = {
    "env": "production",
    "admin_token": "x" * 32,
    "s3_access_key": "key",
    "s3_secret_key": "secret",
    "s3_endpoint_url": "https://acc.r2.cloudflarestorage.com",
    "cors_origins": "https://photo.example.com",
    "ai_use_mock_providers": False,
    "gemini_api_key": "g",
    "database_url": "postgresql+psycopg://aiphoto:strong@postgres:5432/aiphoto",
}


def test_good_production_settings_load() -> None:
    assert Settings(_env_file=None, **GOOD).env == "production"


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"admin_token": "short"}, "ADMIN_TOKEN"),
        ({"s3_secret_key": ""}, "S3_ACCESS_KEY"),
        ({"s3_endpoint_url": "http://minio:9000"}, "S3_ENDPOINT_URL"),
        ({"cors_origins": "http://photo.example.com"}, "CORS_ORIGINS"),
        ({"ai_use_mock_providers": True}, "AI_USE_MOCK_PROVIDERS"),
        ({"gemini_api_key": ""}, "GEMINI_API_KEY"),
        ({"database_url": "postgresql+psycopg://aiphoto:aiphoto@db/aiphoto"}, "DATABASE_URL"),
    ],
)
def test_unsafe_production_settings_are_refused(override: dict, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        Settings(_env_file=None, **{**GOOD, **override})


def test_mock_ai_allowed_on_staging_when_asked() -> None:
    Settings(_env_file=None, **{**GOOD, "ai_use_mock_providers": True, "allow_mock_ai_in_production": True})


def test_development_is_not_checked() -> None:
    assert Settings(_env_file=None, env="development").ai_use_mock_providers


PAY = {"payment_provider": "chapa", "chapa_secret_key": "CHASECK_TEST-abc", "public_api_url": "https://api.example.com",
       "web_app_url": "https://photo.example.com"}  # fmt: skip


def test_chapa_production_settings_load() -> None:
    assert Settings(_env_file=None, **GOOD, **PAY).payment_provider == "chapa"


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"chapa_secret_key": "sk_live_123"}, "CHAPA_SECRET_KEY"),
        ({"chapa_base_url": "http://api.chapa.co"}, "CHAPA_BASE_URL"),
        ({"web_app_url": "http://photo.example.com"}, "WEB_APP_URL"),
    ],
)
def test_unsafe_chapa_settings_are_refused(override: dict, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        Settings(_env_file=None, **{**GOOD, **PAY, **override})
