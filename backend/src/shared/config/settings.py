import os
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- App ---
    APP_NAME: str = "TensorFlow AI"
    APP_ENV: Literal["development", "test", "production"] = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    # --- Security ---
    JWT_SECRET_KEY: str = Field(..., min_length=32)
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 8  # 8h; see ADR-004

    # --- Database ---
    DATABASE_URL: str = Field(...)
    # Optional direct (non-pooled) URL used only by Alembic and the seed script.
    # Poolers such as Neon's "-pooler" host are for application traffic, not DDL.
    DIRECT_DATABASE_URL: str | None = None

    # Abuse limits, enforced in the database so they hold across serverless
    # instances. See src/shared/ratelimit/limiter.py. 0 disables a rule.
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_LOGIN_PER_IP_PER_5MIN: int = 30
    RATE_LIMIT_LOGIN_FAILURES_PER_IP_EMAIL_PER_15MIN: int = 5
    RATE_LIMIT_LOGIN_FAILURES_PER_EMAIL_PER_HOUR: int = 20
    RATE_LIMIT_REGISTER_PER_IP_PER_HOUR: int = 5
    RATE_LIMIT_JOBS_PER_USER_PER_HOUR: int = 20
    RATE_LIMIT_APPLICATIONS_PER_USER_PER_HOUR: int = 30
    MAX_ACTIVE_JOBS_PER_RECRUITER: int = 50
    # Read the client IP from X-Forwarded-For. Only safe behind a proxy that
    # overwrites the header. Vercel does, and sets VERCEL=1 automatically.
    TRUST_PROXY_HEADERS: bool = Field(default_factory=lambda: bool(os.environ.get("VERCEL")))

    # Connection pool. Defaults are deliberately small: on serverless each
    # instance holds its own pool, and Neon's PgBouncer multiplexes them.
    DB_POOL_SIZE: int = 2
    DB_MAX_OVERFLOW: int = 3
    DB_POOL_RECYCLE_SECONDS: int = 300
    DB_CONNECT_TIMEOUT_SECONDS: int = 15

    # --- CORS ---
    CORS_ORIGINS: str = "http://localhost:5173"

    # --- AI Provider (see ADR-006) ---
    AI_PROVIDER: Literal["mock", "openai_compatible"] = "mock"
    AI_API_KEY: str | None = None
    AI_BASE_URL: str = "https://api.openai.com/v1"
    AI_MODEL: str = "gpt-4o-mini"
    # Spend guards, stored in the database so they hold across serverless
    # instances. Registration is open, so anyone can become a recruiter.
    AI_DAILY_LIMIT_PER_USER: int = 20
    AI_DAILY_LIMIT_GLOBAL: int = 300

    # --- Logging ---
    LOG_LEVEL: str = "INFO"

    @field_validator("DATABASE_URL", "DIRECT_DATABASE_URL")
    @classmethod
    def normalize_database_url(cls, v: str | None) -> str | None:
        # SQLAlchemy 2.x + psycopg require "postgresql+psycopg://", but
        # managed providers (Neon, Supabase) hand out "postgres://" or "postgresql://".
        if v is None:
            return v
        if v.startswith("postgres://"):
            v = v.replace("postgres://", "postgresql+psycopg://", 1)
        elif v.startswith("postgresql://") and "+psycopg" not in v:
            v = v.replace("postgresql://", "postgresql+psycopg://", 1)
        return v

    @property
    def migration_database_url(self) -> str:
        return self.DIRECT_DATABASE_URL or self.DATABASE_URL

    @model_validator(mode="after")
    def validate_production(self) -> "Settings":
        """Fail fast on unsafe production configuration instead of serving it."""
        if self.APP_ENV != "production":
            return self
        problems: list[str] = []
        if self.JWT_SECRET_KEY.startswith("change-this"):
            problems.append("JWT_SECRET_KEY is still the .env.example placeholder")
        for origin in self.cors_origins_list:
            if origin == "*" or "localhost" in origin or "127.0.0.1" in origin:
                problems.append(f"CORS_ORIGINS contains '{origin}'; set the deployed frontend origin")
            elif not origin.startswith("https://"):
                problems.append(f"CORS_ORIGINS entry '{origin}' must be https in production")
        if self.DATABASE_URL.startswith("sqlite"):
            problems.append("DATABASE_URL must be PostgreSQL in production")
        if self.AI_PROVIDER == "openai_compatible" and not self.AI_API_KEY:
            # Without this the factory would silently serve mock text to real users.
            problems.append("AI_PROVIDER=openai_compatible requires AI_API_KEY")
        if problems:
            raise ValueError("Unsafe production configuration: " + "; ".join(problems))
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip().rstrip("/") for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
