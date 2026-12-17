"""WorkflowHub Platform SSO: sign in with the platform token the gate hands to the page.

Mounted at /api (outside /api/v1) because WorkflowHub looks for exactly
GET /api/auth/platform-config and POST /api/auth/platform-session.

The platform token is the session. This endpoint checks it, creates the user on a first visit
and returns the user's profile; from then on the browser sends the token as Bearer on every call.
It is separate from /login because it fires on page loads and must not use up the login rate limit.

TRUST: the browser only relays the token. The identity comes from the platform's auth service.
"""
import logging

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from app.api.deps import DbSession
from app.api.v1.auth import platform_token_response
from app.core.config import settings
from app.core.errors import NotFoundError
from app.schemas.auth import TokenOut
from app.schemas.common import TimeZoneName

log = logging.getLogger("calendar.sso")

router = APIRouter(prefix="/auth", tags=["platform sso"])


class PlatformSessionIn(BaseModel):
    token: str = Field(min_length=1, max_length=8192)
    # Used only when the account is created on this visit.
    timezone: TimeZoneName | None = None


@router.get("/platform-config")
def platform_config() -> dict:
    """Public. {"sso_enabled": true} tells WorkflowHub to put its sign-in gate in front of the app."""
    return {"sso_enabled": settings.platform_sso_enabled, "auth_mode": settings.wfh_auth_mode}


@router.post("/platform-session", response_model=TokenOut)
def platform_session(data: PlatformSessionIn, response: Response, db: DbSession):
    """Turn a verified platform login into a My Calendar session (auto-provisioned by e-mail)."""
    if not settings.platform_sso_enabled:
        raise NotFoundError("Platform SSO is not enabled")
    result = platform_token_response(response, db, data.token.strip(), data.timezone)
    log.info("[SSO] session started for user id=%s", result.user.id)
    return result
