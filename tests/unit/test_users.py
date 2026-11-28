import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError

from app.models.user import User


def test_registration_preserves_unrelated_integrity_error(client, db_session):
    def invalidate_password_hash(mapper, connection, user):
        user.password_hash = None

    event.listen(User, "before_insert", invalidate_password_hash)
    try:
        with pytest.raises(IntegrityError):
            client.post(
                "/api/users/register",
                json={
                    "email": "invalid-insert@example.com",
                    "display_name": "Invalid insert",
                    "password": "password123",
                },
            )
    finally:
        event.remove(User, "before_insert", invalidate_password_hash)
        db_session.rollback()
    assert db_session.query(User).count() == 0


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


def test_get_my_transactions(client: TestClient):
    import uuid

    # Register user 1
    reg1 = client.post(
        "/api/users/register",
        json={
            "display_name": "Tx User 1",
            "email": f"tx1_{uuid.uuid4()}@example.com",
            "password": "password123",
        },
    )
    u1_data = reg1.json()
    token1 = u1_data["access_token"]
    u1_id = u1_data["id"]
    headers1 = {"Authorization": f"Bearer {token1}"}

    # Register user 2
    reg2 = client.post(
        "/api/users/register",
        json={
            "display_name": "Tx User 2",
            "email": f"tx2_{uuid.uuid4()}@example.com",
            "password": "password123",
        },
    )
    u2_data = reg2.json()
    u2_id = u2_data["id"]
    headers2 = {"Authorization": f"Bearer {u2_data['access_token']}"}

    # Create group and add user 2
    group_res = client.post(
        "/api/groups",
        json={"name": "Tx Group"},
        headers=headers1,
    )
    group_id = group_res.json()["id"]
    client.post(
        f"/api/groups/{group_id}/members",
        json={"user_id": u2_id},
        headers=headers1,
    )

    # 1. User 1 adds an expense of 1000 split equally between User 1 and User 2
    client.post(
        f"/api/groups/{group_id}/expenses",
        json={
            "payer_id": u1_id,
            "amount_minor": 1000,
            "split_type": "equal",
            "description": "Lunch",
            "spec": [u1_id, u2_id],
        },
        headers={**headers1, "Idempotency-Key": f"tx-exp-{uuid.uuid4()}"},
    )

    # 2. User 2 settles 500 to User 1
    client.post(
        f"/api/groups/{group_id}/settlements",
        json={"to_user": u1_id, "amount_minor": 500},
        headers={**headers2, "Idempotency-Key": f"tx-set-{uuid.uuid4()}"},
    )

    # Query User 1 transactions
    res1 = client.get("/api/users/me/transactions", headers=headers1)
    assert res1.status_code == 200
    txs1 = res1.json()
    assert len(txs1) == 2
    kinds1 = {t["kind"] for t in txs1}
    assert "expense" in kinds1
    assert "settlement" in kinds1

    # Query User 2 transactions
    res2 = client.get("/api/users/me/transactions", headers=headers2)
    assert res2.status_code == 200
    txs2 = res2.json()
    assert len(txs2) == 2
