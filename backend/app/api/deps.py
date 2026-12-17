from typing import Annotated

from fastapi import Depends
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AuthError
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import User
from app.services import platform
from app.services.auth import platform_user

_bearer = HTTPBearer(auto_error=False, description="This app's access token, or a WorkflowHub platform token")
_wfh_user = APIKeyHeader(
    name="X-Wfh-User",
    auto_error=False,
    scheme_name="WorkflowHubUser",
    description="Signed by WorkflowHub on calls from AI agents and other apps",
)
_auth_token = APIKeyHeader(
    name="X-Auth-Token",
    auto_error=False,
    scheme_name="PlatformToken",
    description="The caller's WorkflowHub platform token (scripts, Postman, other apps)",
)

DbSession = Annotated[Session, Depends(get_db)]


def _from_platform(db: Session, ident: platform.PlatformIdentity | None) -> User:
    if ident is None:
        raise AuthError("Invalid or expired platform session", code="invalid_platform_token")
    return platform_user(db, ident)


def get_current_user(
    db: DbSession,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    wfh_user: Annotated[str | None, Depends(_wfh_user)],
    auth_token: Annotated[str | None, Depends(_auth_token)],
) -> User:
    """The signed-in user, from (in order) X-Wfh-User, a Bearer token, or X-Auth-Token."""
    if wfh_user:
        return _from_platform(db, platform.decode_wfh_user(wfh_user))

    if creds is not None and creds.scheme.lower() == "bearer":
        token = creds.credentials
        user_id = decode_access_token(token)
        if user_id is not None:
            user = db.get(User, user_id)
            if user is None or not user.is_active:
                raise AuthError("Invalid or expired token", code="invalid_token")
            return user
        # Not ours: a platform token sent as Bearer, as our own pages do on WorkflowHub. Elsewhere,
        # anything that isn't even a JWT is refused without asking the platform.
        maybe_platform = settings.platform_login or token.count(".") == 2
        if settings.platform_sso_enabled and maybe_platform and not platform.is_own_access_token(token):
            ident = platform.verify_platform_token(token)
            if ident is not None:
                return platform_user(db, ident)
        raise AuthError("Invalid or expired token", code="invalid_token")

    if auth_token and settings.platform_sso_enabled:
        return _from_platform(db, platform.verify_platform_token(auth_token))

    raise AuthError("Not authenticated")


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_platform_token(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    auth_token: Annotated[str | None, Depends(_auth_token)],
) -> str | None:
    """The caller's platform token, for calling other WorkflowHub apps as them. Use with CurrentUser,
    which checks it; None when they signed in another way."""
    if auth_token:
        return auth_token.strip() or None
    if creds is not None and creds.scheme.lower() == "bearer" and settings.platform_sso_enabled:
        token = creds.credentials
        if not platform.is_own_access_token(token):
            return token
    return None


PlatformToken = Annotated[str | None, Depends(get_platform_token)]
