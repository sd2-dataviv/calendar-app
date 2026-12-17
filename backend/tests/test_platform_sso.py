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
        self.passwords: dict[tuple[str, str], str] = {}
        self.calls = 0
        self.down = False

    def post(self, url, json=None, timeout=None):
        assert url == settings.wfh_auth_service_url.rstrip("/") + "/users/login"
        if self.down:
            raise httpx.ConnectError("refused")
        token = self.passwords.get((json["email"], json["password"]))
        if token is None:
            return httpx.Response(401, json={"detail": "Wrong email or password"})
        return httpx.Response(200, json={"access_token": token})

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
    monkeypatch.setattr(platform.httpx, "post", fake.post)
    platform.clear_cache()
    yield fake
    platform.clear_cache()


TOKEN_A = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiI0MiJ9.signature-a"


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
    auth_service.tokens[TOKEN_A] = {"sub": "42", "email": "New.Person@Example.com", "full_name": "New Person"}
    r = _session(client, TOKEN_A, timezone="Asia/Kolkata")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["user"]["email"] == "new.person@example.com"
    assert body["user"]["full_name"] == "New Person"
    assert body["user"]["preferences"]["timezone"] == "Asia/Kolkata"
    # The platform token is the session: no tokens of our own.
    assert body["access_token"] == TOKEN_A and body["platform_session"] is True
    assert COOKIE not in r.cookies

    headers = {"Authorization": f"Bearer {body['access_token']}"}
    assert client.get(f"{API}/users/me", headers=headers).json()["email"] == "new.person@example.com"
    cals = client.get(f"{API}/calendars", headers=headers).json()
    assert {c["type"] for c in cals} == {"personal", "professional"}

    # A later visit maps to the same account.
    again = _session(client, TOKEN_A).json()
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


def test_platform_id_outlives_an_email_change(client, auth_service, db):
    auth_service.tokens["t1"] = {"sub": "77", "email": "old.name@example.com", "full_name": "Sam"}
    first = _session(client, "t1").json()["user"]
    auth_service.tokens["t2"] = {"sub": "77", "email": "new.name@example.com", "full_name": "Sam"}
    second = _session(client, "t2").json()["user"]
    assert second["id"] == first["id"] and second["email"] == "new.name@example.com"
    # Someone else who is later given the old address gets their own, empty account.
    auth_service.tokens["t3"] = {"sub": "78", "email": "old.name@example.com"}
    assert _session(client, "t3").json()["user"]["id"] != first["id"]


def test_email_of_another_platform_account_is_not_taken_over(client, auth_service):
    auth_service.tokens["t1"] = {"sub": "80", "email": "shared@example.com"}
    auth_service.tokens["t2"] = {"sub": "81", "email": "shared@example.com"}
    assert _session(client, "t1").status_code == 200
    assert _session(client, "t2").status_code == 409


def test_revoked_platform_token_ends_the_session(client, auth_service):
    auth_service.tokens[TOKEN_A] = {"sub": "42", "email": "out@example.com"}
    headers = {"Authorization": f"Bearer {_session(client, TOKEN_A).json()['access_token']}"}
    assert client.get(f"{API}/users/me", headers=headers).status_code == 200
    del auth_service.tokens[TOKEN_A]  # signed out of the platform
    platform.clear_cache()  # ... and the minute of caching is over
    assert client.get(f"{API}/users/me", headers=headers).status_code == 401


@pytest.mark.parametrize("claims", [{"sub": "5"}, {"sub": "5", "type": "access"}, None])
def test_any_platform_token_works_after_sign_in(client, auth_service, monkeypatch, claims):
    """Whatever the platform's token looks like inside, a token accepted at sign-in is accepted on
    the next call too (it once wasn't: "type": "access" made it pass for an expired one of ours)."""
    monkeypatch.setattr(settings, "platform_login", True)
    secret = "the-platforms-own-secret-0123456789abcdef"
    token = jwt.encode(claims, secret, algorithm="HS256") if claims else "opaque-platform-token"
    auth_service.tokens[token] = {"sub": "5", "email": "any@example.com"}
    bearer = {"Authorization": f"Bearer {_session(client, token).json()['access_token']}"}
    assert client.get(f"{API}/users/me", headers=bearer).status_code == 200


def test_platform_login_form(client, auth_service, monkeypatch):
    monkeypatch.setattr(settings, "platform_login", True)
    assert client.get(f"{API}/meta").json()["platform_login"] is True
    auth_service.tokens[TOKEN_A] = {"sub": "42", "email": "form@example.com", "full_name": "Form User"}
    auth_service.passwords[("form@example.com", "platform-pw")] = TOKEN_A

    def login(password):
        return client.post(
            f"{API}/auth/login",
            json={"email": "form@example.com", "password": password, "timezone": "Asia/Kolkata"},
        )

    r = login("platform-pw")
    assert r.status_code == 200 and r.json()["access_token"] == TOKEN_A
    assert r.json()["user"]["preferences"]["timezone"] == "Asia/Kolkata"
    assert login("wrong").status_code == 401
    auth_service.down = True
    assert login("platform-pw").status_code == 503
    auth_service.down = False

    # No local accounts or passwords.
    new = {"email": "victim@example.com", "password": "password123", "full_name": "Squatter"}
    assert client.post(f"{API}/auth/register", json=new).status_code == 403
    r = client.post(
        f"{API}/users/me/password", headers={"Authorization": f"Bearer {TOKEN_A}"},
        json={"current_password": "x", "new_password": "password123"},
    )
    assert r.status_code == 403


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
