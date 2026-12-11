import os
import uuid

# Point the app at the test database *before* any app module reads settings.
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://calendar:calendar@db:5432/calendar_test"
)
os.environ["RATE_LIMIT_ENABLED"] = "false"

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def engine():
    eng = create_engine(settings.database_url)
    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "alembic"))
    cfg.attributes["url"] = settings.database_url
    command.upgrade(cfg, "head")  # exercise the real migrations
    yield eng
    eng.dispose()


@pytest.fixture
def db(engine):
    """Each test runs inside a transaction that is rolled back afterwards."""
    conn = engine.connect()
    trans = conn.begin()
    session = Session(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False)
    try:
        yield session
    finally:
        session.close()
        trans.rollback()
        conn.close()


@pytest.fixture
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


API = settings.api_prefix


class ApiUser:
    def __init__(self, client: TestClient, data: dict):
        self.client = client
        self.token = data["access_token"]
        self.user = data["user"]
        self.headers = {"Authorization": f"Bearer {self.token}"}

    def get(self, path, **kw):
        return self.client.get(API + path, headers=self.headers, **kw)

    def post(self, path, **kw):
        return self.client.post(API + path, headers=self.headers, **kw)

    def put(self, path, **kw):
        return self.client.put(API + path, headers=self.headers, **kw)

    def patch(self, path, **kw):
        return self.client.patch(API + path, headers=self.headers, **kw)

    def delete(self, path, **kw):
        return self.client.delete(API + path, headers=self.headers, **kw)


@pytest.fixture
def make_user(client):
    def _make(email: str | None = None, timezone: str = "UTC", password: str = "password123") -> ApiUser:
        email = email or f"user-{uuid.uuid4().hex[:8]}@example.com"
        r = client.post(
            f"{API}/auth/register",
            json={"email": email, "password": password, "full_name": "Test User", "timezone": timezone},
        )
        assert r.status_code == 201, r.text
        return ApiUser(client, r.json())

    return _make


@pytest.fixture
def user(make_user) -> ApiUser:
    return make_user()
