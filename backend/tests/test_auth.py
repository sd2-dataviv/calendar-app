from app.core.config import settings
from tests.conftest import API

COOKIE = settings.refresh_cookie_name


def _register(client, email="alice@example.com", password="password123"):
    return client.post(
        f"{API}/auth/register",
        json={"email": email, "password": password, "full_name": "Alice", "timezone": "Asia/Kolkata"},
    )


def test_register_seeds_defaults_and_sets_cookie(client):
    r = _register(client, email="Alice@Example.COM")
    assert r.status_code == 201
    body = r.json()
    assert body["user"]["email"] == "alice@example.com"
    assert body["user"]["preferences"]["timezone"] == "Asia/Kolkata"
    assert body["token_type"] == "bearer"
    assert COOKIE in r.cookies
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    cals = client.get(f"{API}/calendars", headers=headers).json()
    assert {c["type"] for c in cals} == {"personal", "professional"}
    assert sum(c["is_default"] for c in cals) == 1
    cats = client.get(f"{API}/categories", headers=headers).json()
    assert {c["name"] for c in cats} == {"Personal", "Work", "Meeting", "Holiday"}


def test_register_duplicate_email_case_insensitive(client):
    assert _register(client).status_code == 201
    r = _register(client, email="ALICE@example.com")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "email_taken"


def test_register_validation(client):
    r = client.post(f"{API}/auth/register", json={"email": "bad", "password": "short", "full_name": " "})
    assert r.status_code == 422
    fields = {d["field"] for d in r.json()["error"]["details"]}
    assert {"email", "password", "full_name"} <= fields


def test_register_rejects_unknown_timezone(client):
    r = client.post(
        f"{API}/auth/register",
        json={"email": "x@example.com", "password": "password123", "full_name": "X", "timezone": "Mars/Base"},
    )
    assert r.status_code == 422


def test_login_success_and_wrong_password(client):
    _register(client)
    ok = client.post(f"{API}/auth/login", json={"email": "alice@example.com", "password": "password123"})
    assert ok.status_code == 200
    assert ok.json()["access_token"]
    bad = client.post(f"{API}/auth/login", json={"email": "alice@example.com", "password": "nope-nope"})
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "invalid_credentials"
    missing = client.post(f"{API}/auth/login", json={"email": "nobody@example.com", "password": "x"})
    assert missing.status_code == 401


def test_protected_route_requires_token(client):
    assert client.get(f"{API}/users/me").status_code == 401
    r = client.get(f"{API}/users/me", headers={"Authorization": "Bearer garbage"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "invalid_token"


def test_refresh_rotates_and_detects_reuse(client):
    from datetime import UTC, datetime, timedelta

    from freezegun import freeze_time

    r = _register(client)
    old = r.cookies[COOKIE]
    client.cookies.clear()

    r1 = client.post(f"{API}/auth/refresh", cookies={COOKIE: old})
    assert r1.status_code == 200
    new = r1.cookies[COOKIE]
    assert new != old
    client.cookies.clear()

    # Immediate reuse (multi-tab race) is rejected but does not revoke the new token.
    assert client.post(f"{API}/auth/refresh", cookies={COOKIE: old}).status_code == 401
    client.cookies.clear()

    # Later reuse of the rotated token looks like theft: it revokes the whole family.
    with freeze_time(datetime.now(UTC) + timedelta(minutes=5)):
        reuse = client.post(f"{API}/auth/refresh", cookies={COOKIE: old})
        assert reuse.status_code == 401
        client.cookies.clear()
        assert client.post(f"{API}/auth/refresh", cookies={COOKIE: new}).status_code == 401


def test_refresh_without_cookie(client):
    r = client.post(f"{API}/auth/refresh")
    assert r.status_code == 401


def test_logout_revokes_refresh_token(client):
    r = _register(client)
    token = r.cookies[COOKIE]
    client.cookies.clear()
    out = client.post(f"{API}/auth/logout", cookies={COOKIE: token})
    assert out.status_code == 204
    client.cookies.clear()
    assert client.post(f"{API}/auth/refresh", cookies={COOKIE: token}).status_code == 401


def test_change_password(user, client):
    r = user.post("/users/me/password", json={"current_password": "wrong", "new_password": "newpassword1"})
    assert r.status_code == 401
    r = user.post("/users/me/password", json={"current_password": "password123", "new_password": "newpassword1"})
    assert r.status_code == 204
    email = user.user["email"]
    assert client.post(f"{API}/auth/login", json={"email": email, "password": "newpassword1"}).status_code == 200


def test_profile_and_preferences(user):
    r = user.patch("/users/me", json={"full_name": "Renamed"})
    assert r.json()["full_name"] == "Renamed"
    r = user.put(
        "/users/me/preferences",
        json={"timezone": "America/New_York", "week_start": 1, "default_view": "month", "time_format": "24h"},
    )
    assert r.status_code == 200
    p = r.json()
    assert (p["timezone"], p["week_start"], p["default_view"], p["time_format"]) == (
        "America/New_York", 1, "month", "24h",
    )
    assert user.put("/users/me/preferences", json={"week_start": 5}).status_code == 422


def test_rate_limit(client, monkeypatch):
    from app.core import rate_limit

    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "auth_rate_limit_per_minute", 3)
    rate_limit.reset_rate_limits()
    codes = [
        client.post(f"{API}/auth/login", json={"email": "z@example.com", "password": "x"}).status_code
        for _ in range(4)
    ]
    rate_limit.reset_rate_limits()
    assert codes == [401, 401, 401, 429]
