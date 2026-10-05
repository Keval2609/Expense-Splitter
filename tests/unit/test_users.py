from fastapi.testclient import TestClient


def test_register_user(client: TestClient):
    response = client.post(
        "/api/users/register",
        json={
            "display_name": "testuser",
            "email": "testuser@example.com",
            "password": "password123",
        },
    )
    assert response.status_code == 201
    data = response.json()
    assert data["display_name"] == "testuser"
    assert data["email"] == "testuser@example.com"
    assert "id" in data


def test_register_duplicate_user(client: TestClient):
    # First register
    client.post(
        "/api/users/register",
        json={
            "display_name": "testuser2",
            "email": "testuser2@example.com",
            "password": "password123",
        },
    )
    # Register again with same email
    response = client.post(
        "/api/users/register",
        json={
            "display_name": "testuser3",
            "email": "testuser2@example.com",
            "password": "password123",
        },
    )
    assert response.status_code == 400


def test_login_user(client: TestClient):
    # Register
    client.post(
        "/api/users/register",
        json={
            "display_name": "testuser4",
            "email": "testuser4@example.com",
            "password": "password123",
        },
    )
    # Login
    response = client.post(
        "/api/users/login",
        data={"username": "testuser4@example.com", "password": "password123"},
    )
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"


def test_read_users_me(client: TestClient):
    # Register and login
    client.post(
        "/api/users/register",
        json={
            "display_name": "testuser5",
            "email": "testuser5@example.com",
            "password": "password123",
        },
    )
    login_resp = client.post(
        "/api/users/login",
        data={"username": "testuser5@example.com", "password": "password123"},
    )
    token = login_resp.json()["access_token"]

    # Get me
    response = client.get("/api/users/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    data = response.json()
    assert data["display_name"] == "testuser5"
