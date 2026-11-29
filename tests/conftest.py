import os
import uuid
from types import SimpleNamespace

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from app.config import settings
from app.db import get_db
from app.main import app
from app.services.rate_limit import SlidingWindowLimiter

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL") or settings.TEST_DATABASE_URL
if not TEST_DATABASE_URL:
    raise RuntimeError("TEST_DATABASE_URL must point to a dedicated test database.")
if TEST_DATABASE_URL == settings.DATABASE_URL or "_test" not in TEST_DATABASE_URL:
    raise RuntimeError(
        "TEST_DATABASE_URL must be a dedicated database whose name contains '_test'."
    )

engine = create_engine(TEST_DATABASE_URL)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
TRUNCATE_TABLES = "TRUNCATE TABLE expense_splits, settlements, expenses, group_members, groups, users RESTART IDENTITY CASCADE"


def truncate_database(db_engine: Engine) -> None:
    with db_engine.begin() as connection:
        connection.execute(text(TRUNCATE_TABLES))


@pytest.fixture(scope="session")
def db_engine() -> Engine:
    alembic_config = Config("alembic.ini")
    alembic_config.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    command.upgrade(alembic_config, "head")
    yield engine
    engine.dispose()


@pytest.fixture(scope="function")
def db_session(db_engine: Engine) -> Session:
    truncate_database(db_engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        truncate_database(db_engine)


@pytest.fixture(autouse=True)
def isolated_auth_limiter(monkeypatch):
    monkeypatch.setattr(
        app.state,
        "auth_limiter",
        SlidingWindowLimiter(settings.AUTH_RATE_LIMIT_MAX_KEYS),
    )


@pytest.fixture(scope="function")
def client(db_session: Session):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def user_token_headers(client):
    response = client.post(
        "/api/users/register",
        json={
            "email": f"test_{uuid.uuid4()}@example.com",
            "password": "password",
            "display_name": "Test User",
        },
    )
    assert response.status_code in (200, 201), response.text

    data = response.json()
    assert "access_token" in data, data
    return {"Authorization": f"Bearer {data['access_token']}"}, SimpleNamespace(
        id=data["id"]
    )


@pytest.fixture
def group_with_members(client, user_token_headers):
    headers, user = user_token_headers
    response = client.post(
        "/api/groups/",
        json={"name": "Test Group", "currency": "USD"},
        headers=headers,
    )
    assert response.status_code in (200, 201), response.text
    group = response.json()

    second_user_res = client.post(
        "/api/users/register",
        json={
            "email": f"member_{uuid.uuid4()}@example.com",
            "password": "password",
            "display_name": "Test Member",
        },
    )
    assert second_user_res.status_code in (200, 201), second_user_res.text
    second_user_data = second_user_res.json()
    response = client.post(
        f"/api/groups/{group['id']}/members",
        json={"user_id": second_user_data["id"]},
        headers=headers,
    )
    assert response.status_code in (200, 201), response.text

    group["members"] = [
        SimpleNamespace(id=user.id),
        SimpleNamespace(id=second_user_data["id"]),
    ]
    group["member_headers"] = [
        headers,
        {"Authorization": f"Bearer {second_user_data['access_token']}"},
    ]
    return group
