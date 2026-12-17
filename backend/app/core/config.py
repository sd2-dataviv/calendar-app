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

    # E-mail notifications. An empty SMTP_HOST disables e-mail entirely.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "My Calendar <no-reply@localhost>"
    smtp_starttls: bool = False
    smtp_ssl: bool = False
    smtp_timeout_seconds: int = 15
    app_url: str = "http://localhost:3000"

    # ICS import
    ics_max_bytes: int = 5 * 1024 * 1024

    # Scheduling assistant: an OpenAI-compatible LLM with tool calling. An empty key disables it.
    llm_base_url: str = "https://llm.instavivai.com/v1"
    llm_api_key: str = ""
    llm_model: str = "auto"
    llm_max_tokens: int = 2048  # the most the INSTAVIV LLM allows; its default of 512 cuts answers short
    llm_timeout_seconds: int = 180
    # Second way to LLM_BASE_URL's server when its public address can't be reached: a host name or IP to
    # connect to instead. The certificate is still checked against the host in LLM_BASE_URL.
    llm_fallback_host: str = ""
    assistant_max_steps: int = 6

    # WorkflowHub platform integration. WorkflowHub injects these into every service at start;
    # the defaults only matter when the app runs outside the platform.
    wfh_auth_service_url: str = "http://localhost:5001/api"
    wfh_auth_mode: str = "platform"  # "none" turns platform sign-in off
    # True on WorkflowHub: the login form takes platform credentials and there are no local passwords
    # (no sign-up, no password change), so nobody can pre-register someone else's e-mail here.
    platform_login: bool = False
    wfh_app_api_secret: str = ""  # verifies X-Wfh-User on calls from agents / other apps
    wfh_app_api_audience: str = ""
    wfh_token_cache_seconds: int = 60

    # Meet Mind video meetings. WorkflowHub injects the first two because node.yaml lists meet-mind-ai
    # under `uses:`; without MEET_MIND_AI_API_URL the feature is off.
    meet_mind_ai_api_url: str = ""
    wfh_app_key: str = ""
    meet_mind_web_url: str = "https://meet-mind-ai.instavivai.com"  # where people open the meeting

    @property
    def platform_sso_enabled(self) -> bool:
        return self.wfh_auth_mode.strip().lower() != "none"

    @property
    def assistant_enabled(self) -> bool:
        return bool(self.llm_base_url and self.llm_model and self.llm_api_key.strip())

    @property
    def meet_mind_enabled(self) -> bool:
        return bool(self.meet_mind_ai_api_url.strip())

    @property
    def email_enabled(self) -> bool:
        return bool(self.smtp_host)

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
