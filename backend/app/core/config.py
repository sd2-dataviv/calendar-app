from functools import lru_cache
from typing import Annotated

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "My Calendar API"
    api_prefix: str = "/api/v1"

    database_url: str = "postgresql+psycopg://calendar:calendar@localhost:5432/calendar"
    test_database_url: str = "postgresql+psycopg://calendar:calendar@localhost:5432/calendar_test"
    redis_url: str = "redis://localhost:6379/0"

    jwt_secret: str = "change-me"
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 7
    refresh_cookie_name: str = "refresh_token"
    cookie_secure: bool = False

    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]

    rate_limit_enabled: bool = True
    auth_rate_limit_per_minute: int = 10

    reminder_poll_seconds: int = 30
    max_event_range_days: int = 400

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_origins(cls, v):
        if isinstance(v, str) and not v.startswith("["):
            return [o.strip() for o in v.split(",") if o.strip()]
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
