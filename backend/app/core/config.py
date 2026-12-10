from functools import lru_cache
from typing import List
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_DEV_JWT_SECRET = "kinetiq-dev-secret-change-in-production-32chars"


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "KINETIQ"
    app_version: str = "1.0.0"
    app_env: str = "development"
    log_level: str = "INFO"

    # Security & JWT
    jwt_secret_key: str = DEFAULT_DEV_JWT_SECRET
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440

    # Database (SQLite by default for lightweight 8GB-RAM local dev; PostgreSQL via env)
    database_url: str = "sqlite:///./kinetiq.db"

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        if isinstance(value, str):
            v = value.strip()
            if v.startswith("postgres://"):
                return "postgresql+psycopg://" + v[len("postgres://"):]
            if v.startswith("postgresql://"):
                return "postgresql+psycopg://" + v[len("postgresql://"):]
            return v
        return value

    # Traffic Engine Safety Guardrails
    allow_private_targets: bool = False
    max_virtual_users: int = 100
    max_duration_seconds: int = 300
    max_concurrent_tests: int = 3
    max_user_concurrent_tests: int = 2
    request_timeout_seconds: float = 15.0

    # Rate Limiting (per minute)
    rate_limit_auth_per_minute: int = 30
    rate_limit_tests_per_minute: int = 20

    # CORS
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def validate_production_secrets(self) -> None:
        if self.app_env.lower() == "production":
            if self.jwt_secret_key == DEFAULT_DEV_JWT_SECRET or len(self.jwt_secret_key) < 32:
                raise ValueError(
                    "JWT_SECRET_KEY must be set to a unique random secret (>= 32 chars) in production."
                )


@lru_cache
def get_settings() -> Settings:
    return Settings()
