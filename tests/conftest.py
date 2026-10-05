import os
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.db import get_db
from app.main import app

# For tests, we use the same DB but we can wrap it in transactions or just clear tables.
# Since it's a dev environment, we'll just clear the users table for tests.

database_url = os.environ.get("DATABASE_URL", settings.DATABASE_URL)
if "db:5432" in database_url:
    database_url = database_url.replace("db:5432", "localhost:5432")

engine = create_engine(database_url)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="session")
def db_engine():
    yield engine


@pytest.fixture(scope="function")
def db_session(db_engine):
    connection = db_engine.connect()
    transaction = connection.begin()
    session = TestingSessionLocal(bind=connection)

    yield session

    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture(scope="function")
def client(db_session):
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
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

    user = SimpleNamespace(id=data["id"])
    headers = {"Authorization": f"Bearer {data['access_token']}"}

    return headers, user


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

    second_user_headers = {
        "Authorization": f"Bearer {second_user_data['access_token']}"
    }

    group["members"] = [
        SimpleNamespace(id=user.id),
        SimpleNamespace(id=second_user_data["id"]),
    ]
    group["member_headers"] = [headers, second_user_headers]
    return group
