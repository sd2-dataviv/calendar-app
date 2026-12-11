from tests.conftest import API


def test_error_envelope_shapes(client, user):
    nf = user.get("/events/00000000-0000-0000-0000-000000000000")
    assert nf.status_code == 404
    assert nf.json() == {"error": {"code": "not_found", "message": "Event not found", "details": None}}

    bad_uuid = user.get("/events/not-a-uuid")
    assert bad_uuid.status_code == 422
    assert bad_uuid.json()["error"]["code"] == "validation_error"

    unknown = client.get(f"{API}/does-not-exist")
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "not_found"

    unauth = client.get(f"{API}/tasks")
    assert unauth.status_code == 401
    assert unauth.json()["error"]["code"] == "unauthorized"


def test_health(client):
    assert client.get(f"{API}/health").json() == {"status": "ok"}
