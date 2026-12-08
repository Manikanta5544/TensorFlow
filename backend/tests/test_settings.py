import pytest
from pydantic import ValidationError

from src.shared.config.settings import Settings

GOOD = {
    "APP_ENV": "production",
    "JWT_SECRET_KEY": "x" * 48,
    "DATABASE_URL": "postgresql://u:p@ep-1-pooler.neon.tech/db?sslmode=require",
    "CORS_ORIGINS": "https://app.example.com/",
}


def make(**over):
    return Settings(_env_file=None, **{**GOOD, **over})


def test_production_accepts_safe_config_and_normalizes():
    s = make()
    assert s.DATABASE_URL.startswith("postgresql+psycopg://")
    assert s.cors_origins_list == ["https://app.example.com"]


@pytest.mark.parametrize(
    "over",
    [
        {"JWT_SECRET_KEY": "change-this-to-a-random-secret-at-least-32-characters-long"},
        {"CORS_ORIGINS": "http://localhost:5173"},
        {"CORS_ORIGINS": "*"},
        {"CORS_ORIGINS": "http://app.example.com"},
        {"DATABASE_URL": "sqlite:///x.db"},
    ],
)
def test_production_rejects_unsafe_config(over):
    with pytest.raises(ValidationError):
        make(**over)


def test_development_is_permissive():
    s = make(APP_ENV="development", CORS_ORIGINS="http://localhost:5173")
    assert s.cors_origins_list == ["http://localhost:5173"]


def test_migration_url_prefers_direct():
    s = make(DIRECT_DATABASE_URL="postgres://u:p@ep-1.neon.tech/db")
    assert "-pooler" not in s.migration_database_url
    assert s.migration_database_url.startswith("postgresql+psycopg://")
    assert make().migration_database_url == make().DATABASE_URL


def test_production_rejects_real_ai_provider_without_key():
    with pytest.raises(ValidationError):
        make(AI_PROVIDER="openai_compatible", AI_API_KEY=None)
    assert make(AI_PROVIDER="openai_compatible", AI_API_KEY="k").AI_PROVIDER == "openai_compatible"
