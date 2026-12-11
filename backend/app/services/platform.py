"""WorkflowHub platform identity.

Two ways a request can prove who it is on behalf of the platform:

* A **platform token** (the user's WorkflowHub login). We never decode it ourselves: we ask the
  platform's auth service (``GET {WFH_AUTH_SERVICE_URL}/tokens/details``) who owns it. Answers are
  cached for a minute. Every failure means "not signed in" — an outage never mints a session.
* An **X-Wfh-User** header, added by WorkflowHub when an AI agent or another app calls our API as a
  user. It is an HS256 JWT signed with ``WFH_APP_API_SECRET``; without that secret it is refused.

The e-mail address is the join key between a platform account and a My Calendar user.
Tokens are never logged.
"""
import logging
import threading
import time
from dataclasses import dataclass

import httpx
import jwt

from app.core.config import settings
from app.core.errors import AuthError, UnavailableError
from app.core.security import hash_token

log = logging.getLogger("calendar.sso")

_CACHE_MAX = 1000
_cache: dict[str, tuple[float, "PlatformIdentity"]] = {}
_lock = threading.Lock()


@dataclass(frozen=True)
class PlatformIdentity:
    sub: str
    email: str
    name: str


def _identity(sub, email, name) -> PlatformIdentity:
    email = (email or "").strip().lower()
    return PlatformIdentity(sub=str(sub or ""), email=email, name=(name or "").strip())


def clear_cache() -> None:
    with _lock:
        _cache.clear()


def verify_platform_token(token: str) -> PlatformIdentity | None:
    """Who owns this platform token, per the auth service. None when it is refused.

    Raises UnavailableError (503) when the auth service cannot be reached: still no session,
    but the caller learns it is an outage rather than a bad token.
    """
    token = token.strip()
    if not token:
        return None
    key = hash_token(token)
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
        if hit and hit[0] > now:
            return hit[1]

    url = settings.wfh_auth_service_url.rstrip("/") + "/tokens/details"
    try:
        r = httpx.get(url, headers={"X-Auth-Token": token}, timeout=8)
    except httpx.HTTPError as exc:
        log.warning("[SSO] auth service unreachable: %s", type(exc).__name__)
        raise UnavailableError("The platform's sign-in service is unavailable", code="auth_unavailable") from None
    if r.status_code != 200:
        # The body tells an expired token apart from one minted by another auth service.
        # It is an error message, not a credential.
        log.warning("[SSO] token rejected by auth service (%s): %s", r.status_code, (r.text or "")[:200])
        return None
    try:
        info = r.json() or {}
    except ValueError:
        log.warning("[SSO] auth service sent a non-JSON answer")
        return None
    if not isinstance(info, dict) or not info.get("sub"):
        return None

    ident = _identity(info.get("sub"), info.get("email"), info.get("full_name") or info.get("name"))
    with _lock:
        if len(_cache) >= _CACHE_MAX:
            _cache.clear()
        _cache[key] = (now + settings.wfh_token_cache_seconds, ident)
    return ident


def decode_wfh_user(header: str) -> PlatformIdentity:
    """The user a WorkflowHub-forwarded call (agent / other app) is made for. Raises AuthError."""
    if not settings.wfh_app_api_secret:
        raise AuthError("App API is not enabled", code="app_api_disabled")
    audience = settings.wfh_app_api_audience or None
    try:
        claims = jwt.decode(
            header.strip(),
            settings.wfh_app_api_secret,
            algorithms=["HS256"],
            audience=audience,
            issuer="workflowhub",
            options={"require": ["sub", "iss"], "verify_aud": audience is not None},
        )
    except jwt.PyJWTError as exc:
        log.warning("[API] X-Wfh-User refused: %s", type(exc).__name__)
        raise AuthError("Invalid X-Wfh-User", code="invalid_token") from None
    return _identity(claims.get("sub"), claims.get("email"), claims.get("name"))


def is_own_access_token(token: str) -> bool:
    """True when the token has the shape of this app's own access JWT (signature not checked).

    Used to avoid asking the platform about our own expired tokens.
    """
    try:
        payload = jwt.decode(token, options={"verify_signature": False})
    except jwt.PyJWTError:
        return False
    return isinstance(payload, dict) and payload.get("type") == "access"
