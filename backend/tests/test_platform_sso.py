"""WorkflowHub Platform SSO and agent / app API callers."""
import time
import uuid

import httpx
import jwt
import pytest

from app.core.config import settings
from app.models import User
from app.services import platform
from tests.conftest import API

COOKIE = settings.refresh_cookie_name
SECRET = "test-app-api-secret-0123456789abcdef"
AUDIENCE = "app:my-calendar"


class FakeAuthService:
    """Stands in for GET {WFH_AUTH_SERVICE_URL}/tokens/details."""

    def __init__(self):
        self.tokens: dict[str, dict] = {}
        self.calls = 0
        self.down = False

    def get(self, url, headers=None, timeout=None):
        self.calls += 1
        assert url == settings.wfh_auth_service_url.rstrip("/") + "/tokens/details"
        if self.down:
            raise httpx.ConnectError("refused")
        info = self.tokens.get((headers or {}).get("X-Auth-Token", ""))
        if info is None:
            return httpx.Response(401, json={"detail": "Invalid token"})
        return httpx.Response(200, json=info)


@pytest.fixture
def auth_service(monkeypatch):
    fake = FakeAuthService()
    monkeypatch.setattr(platform.httpx, "get", fake.get)
    platform.clear_cache()
    yield fake
    platform.clear_cache()


def _session(client, token, **extra):
    return client.post("/api/auth/platform-session", json={"token": token, **extra})


def _wfh_user(email, *, secret=SECRET, audience=AUDIENCE, issuer="workflowhub", sub="7", **extra):
    now = int(time.time())
    claims = {"sub": sub, "email": email, "name": "Agent Caller", "iss": issuer, "aud": audience,
              "iat": now, "exp": now + 300, **extra}
    return jwt.encode(claims, secret, algorithm="HS256")


def test_platform_config_enables_the_gate(client):
    r = client.get("/api/auth/platform-config")
    assert r.status_code == 200
    assert r.json()["sso_enabled"] is True


def test_garbage_token_is_refused(client, auth_service):
    r = _session(client, "garbage")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "invalid_platform_token"
    assert COOKIE not in r.cookies


def test_auth_service_down_fails_closed(client, auth_service):
    auth_service.tokens["tok"] = {"sub": "1", "email": "x@example.com"}
    auth_service.down = True
    r = _session(client, "tok")
    assert r.status_code == 503
    assert COOKIE not in r.cookies


def test_first_visit_provisions_user_with_defaults(client, auth_service, db):
    auth_service.tokens["tok-a"] = {"sub": "42", "email": "New.Person@Example.com", "full_name": "New Person"}
    r = _session(client, "tok-a", timezone="Asia/Kolkata")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["user"]["email"] == "new.person@example.com"
    assert body["user"]["full_name"] == "New Person"
    assert body["user"]["preferences"]["timezone"] == "Asia/Kolkata"
    assert COOKIE in r.cookies  # same refresh cookie as a password login

    headers = {"Authorization": f"Bearer {body['access_token']}"}
    assert client.get(f"{API}/users/me", headers=headers).json()["email"] == "new.person@example.com"
    cals = client.get(f"{API}/calendars", headers=headers).json()
    assert {c["type"] for c in cals} == {"personal", "professional"}

    # The refresh cookie works like any other session.
    assert client.post(f"{API}/auth/refresh").status_code == 200

    # A later visit maps to the same account.
    again = _session(client, "tok-a").json()
    assert again["user"]["id"] == body["user"]["id"]
    assert db.query(User).filter(User.email == "new.person@example.com").count() == 1


def test_existing_password_account_is_reused(client, auth_service, make_user):
    existing = make_user(email="bob@example.com")
    auth_service.tokens["tok-b"] = {"sub": "9", "email": "BOB@example.com", "full_name": "Bob"}
    r = _session(client, "tok-b")
    assert r.status_code == 200
    assert r.json()["user"]["id"] == existing.user["id"]
    # The password still works.
    login = client.post(f"{API}/auth/login", json={"email": "bob@example.com", "password": "password123"})
    assert login.status_code == 200


def test_disabled_account_is_forbidden(client, auth_service, make_user, db):
    u = make_user(email="gone@example.com")
    db.get(User, uuid.UUID(u.user["id"])).is_active = False
    db.flush()
    auth_service.tokens["tok-c"] = {"sub": "3", "email": "gone@example.com"}
    r = _session(client, "tok-c")
    assert r.status_code == 403
    assert COOKIE not in r.cookies


def test_platform_account_without_email_is_refused(client, auth_service):
    auth_service.tokens["tok-d"] = {"sub": "4", "email": ""}
    assert _session(client, "tok-d").status_code == 409


def test_token_answers_are_cached(client, auth_service):
    auth_service.tokens["tok-e"] = {"sub": "5", "email": "cache@example.com"}
    assert _session(client, "tok-e").status_code == 200
    assert _session(client, "tok-e").status_code == 200
    assert auth_service.calls == 1


def test_sso_can_be_switched_off(client, auth_service, monkeypatch):
    monkeypatch.setattr(settings, "wfh_auth_mode", "none")
    assert client.get("/api/auth/platform-config").json()["sso_enabled"] is False
    auth_service.tokens["tok-f"] = {"sub": "6", "email": "off@example.com"}
    assert _session(client, "tok-f").status_code == 404
    # Platform tokens are not accepted on the API either.
    assert client.get(f"{API}/users/me", headers={"X-Auth-Token": "tok-f"}).status_code == 401


# ---- API callers: scripts, other apps, AI agents ----

def test_x_auth_token_and_platform_bearer(client, auth_service, make_user):
    owner = make_user(email="carol@example.com")
    owner.post("/tasks", json={"title": "Carol's task"})
    platform_jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiI4In0.platform-signature"
    auth_service.tokens[platform_jwt] = {"sub": "8", "email": "carol@example.com"}

    r = client.get(f"{API}/tasks", headers={"X-Auth-Token": platform_jwt})
    assert r.status_code == 200
    assert [t["title"] for t in r.json()["items"]] == ["Carol's task"]

    r = client.get(f"{API}/tasks", headers={"Authorization": f"Bearer {platform_jwt}"})
    assert r.status_code == 200

    # Not a JWT: never sent to the platform.
    calls = auth_service.calls
    assert client.get(f"{API}/tasks", headers={"Authorization": "Bearer garbage"}).status_code == 401
    assert auth_service.calls == calls

    assert client.get(f"{API}/tasks", headers={"X-Auth-Token": "nope"}).status_code == 401


def test_own_expired_token_is_not_sent_to_the_platform(client, auth_service):
    expired = jwt.encode(
        {"sub": str(uuid.uuid4()), "type": "access", "iat": 0, "exp": 1}, settings.jwt_secret, algorithm="HS256"
    )
    r = client.get(f"{API}/users/me", headers={"Authorization": f"Bearer {expired}"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "invalid_token"
    assert auth_service.calls == 0


def test_x_wfh_user_acts_as_that_user(client, make_user, monkeypatch):
    monkeypatch.setattr(settings, "wfh_app_api_secret", SECRET)
    monkeypatch.setattr(settings, "wfh_app_api_audience", AUDIENCE)
    dana = make_user(email="dana@example.com")
    other = make_user()
    dana.post("/tasks", json={"title": "Dana only"})
    other.post("/tasks", json={"title": "Not Dana's"})

    headers = {"X-Wfh-User": _wfh_user("dana@example.com")}
    r = client.get(f"{API}/tasks", headers=headers)
    assert r.status_code == 200
    assert [t["title"] for t in r.json()["items"]] == ["Dana only"]

    created = client.post(f"{API}/tasks", headers=headers, json={"title": "Added by an agent"})
    assert created.status_code == 201
    assert any(t["title"] == "Added by an agent" for t in dana.get("/tasks").json()["items"])


def test_x_wfh_user_provisions_unknown_user(client, monkeypatch):
    monkeypatch.setattr(settings, "wfh_app_api_secret", SECRET)
    monkeypatch.setattr(settings, "wfh_app_api_audience", AUDIENCE)
    r = client.get(f"{API}/calendars", headers={"X-Wfh-User": _wfh_user("fresh-agent@example.com")})
    assert r.status_code == 200
    assert len(r.json()) == 2


@pytest.mark.parametrize(
    "kwargs",
    [
        {"secret": "wrong-secret-wrong-secret-wrong-secret"},
        {"audience": "app:someone-else"},
        {"issuer": "not-workflowhub"},
        {"exp": 1},
    ],
)
def test_x_wfh_user_rejects_bad_signatures(client, monkeypatch, kwargs):
    monkeypatch.setattr(settings, "wfh_app_api_secret", SECRET)
    monkeypatch.setattr(settings, "wfh_app_api_audience", AUDIENCE)
    r = client.get(f"{API}/tasks", headers={"X-Wfh-User": _wfh_user("eve@example.com", **kwargs)})
    assert r.status_code == 401


def test_x_wfh_user_refused_without_secret(client, monkeypatch):
    monkeypatch.setattr(settings, "wfh_app_api_secret", "")
    r = client.get(f"{API}/tasks", headers={"X-Wfh-User": _wfh_user("eve@example.com")})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "app_api_disabled"
