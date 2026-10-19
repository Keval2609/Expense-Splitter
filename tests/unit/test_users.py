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


def test_update_user_profile_display_name(client: TestClient):
    reg = client.post(
        "/api/users/register",
        json={
            "display_name": "Old Name",
            "email": "update1@example.com",
            "password": "password123",
        },
    )
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    update_res = client.patch(
        "/api/users/me",
        json={"display_name": "New Name"},
        headers=headers,
    )
    assert update_res.status_code == 200
    data = update_res.json()
    assert data["display_name"] == "New Name"
    assert data["email"] == "update1@example.com"


def test_update_user_profile_password(client: TestClient):
    reg = client.post(
        "/api/users/register",
        json={
            "display_name": "User Pwd",
            "email": "update2@example.com",
            "password": "oldpassword123",
        },
    )
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    update_res = client.patch(
        "/api/users/me",
        json={"password": "newpassword123"},
        headers=headers,
    )
    assert update_res.status_code == 200

    # Old password should now fail login
    login_old = client.post(
        "/api/users/login",
        data={"username": "update2@example.com", "password": "oldpassword123"},
    )
    assert login_old.status_code == 401

    # New password should succeed
    login_new = client.post(
        "/api/users/login",
        data={"username": "update2@example.com", "password": "newpassword123"},
    )
    assert login_new.status_code == 200

