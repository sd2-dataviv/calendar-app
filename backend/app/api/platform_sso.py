"""WorkflowHub Platform SSO: exchange a platform token for a My Calendar session.

Mounted at /api (outside /api/v1) because WorkflowHub looks for exactly
GET /api/auth/platform-config and POST /api/auth/platform-session.

platform-session is the password-less twin of /api/v1/auth/login: it returns the same TokenOut
and sets the same refresh cookie (through the same helper), so nothing downstream can tell an
SSO session from a password one. It is a separate endpoint, not a branch of /login, because
it fires on page loads and must not use up the login rate limit.

TRUST: the browser only relays the token. The identity comes from the platform's auth service.
"""
import logging

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from app.api.deps import DbSession
from app.api.v1.auth import _token_response
from app.core.config import settings
from app.core.errors import AuthError, NotFoundError
from app.schemas.auth import TokenOut
from app.schemas.common import TimeZoneName
from app.services import auth as auth_service
from app.services import platform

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
    ident = platform.verify_platform_token(data.token)
    if ident is None:
        raise AuthError("Invalid or expired platform session", code="invalid_platform_token")
    tokens = auth_service.platform_session(db, ident, data.timezone)
    log.info("[SSO] session issued for user id=%s", tokens.user.id)
    return _token_response(response, tokens)
