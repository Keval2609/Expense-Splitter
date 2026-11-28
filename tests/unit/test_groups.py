import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError

from app.models.group import Group, GroupMember


def get_auth_token(client: TestClient, idx: int = 1):
    # Register and login helper
    username = f"user{idx}@example.com"
    client.post(
        "/api/users/register",
        json={
            "display_name": f"User {idx}",
            "email": username,
            "password": "password123",
        },
    )
    resp = client.post(
        "/api/users/login", data={"username": username, "password": "password123"}
    )
    return resp.json()["access_token"]


def test_create_group(client: TestClient):
    token = get_auth_token(client, 1)

    response = client.post(
        "/api/groups",
        json={"name": "Trip to Paris"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Trip to Paris"
    assert "id" in data
    assert len(data["members"]) == 1
    assert data["members"][0]["role"] == "admin"


def test_create_group_rolls_back_when_admin_insert_fails(
    client: TestClient, db_session
):
    token = get_auth_token(client, 7)

    def invalidate_admin_role(mapper, connection, member):
        member.role = None

    event.listen(GroupMember, "before_insert", invalidate_admin_role)
    try:
        with pytest.raises(IntegrityError):
            client.post(
                "/api/groups",
                json={"name": "Failed group"},
                headers={"Authorization": f"Bearer {token}"},
            )
    finally:
        event.remove(GroupMember, "before_insert", invalidate_admin_role)
        db_session.rollback()

    assert db_session.query(Group).count() == 0
    assert db_session.query(GroupMember).count() == 0


def test_add_group_member(client: TestClient):
    token1 = get_auth_token(client, 2)
    token2 = get_auth_token(client, 3)

    # User 2 creates a group
    group_resp = client.post(
        "/api/groups",
        json={"name": "Dinner"},
        headers={"Authorization": f"Bearer {token1}"},
    )
    group_id = group_resp.json()["id"]

    # User 2 adds User 3
    add_resp = client.post(
        f"/api/groups/{group_id}/members",
        json={"email": "user3@example.com"},
        headers={"Authorization": f"Bearer {token1}"},
    )
    assert add_resp.status_code == 201

    # User 3 tries to get the group
    get_resp = client.get(
        f"/api/groups/{group_id}", headers={"Authorization": f"Bearer {token2}"}
    )
    assert get_resp.status_code == 200
    data = get_resp.json()
    assert len(data["members"]) == 2


def test_group_idor_prevention(client: TestClient):
    token1 = get_auth_token(client, 5)  # Group creator
    token2 = get_auth_token(client, 6)  # Unauthorized user

    # User 5 creates a group
    group_resp = client.post(
        "/api/groups",
        json={"name": "Secret Group"},
        headers={"Authorization": f"Bearer {token1}"},
    )
    group_id = group_resp.json()["id"]

    # User 6 tries to get the group
    get_resp = client.get(
        f"/api/groups/{group_id}", headers={"Authorization": f"Bearer {token2}"}
    )
    # Should be forbidden
    assert get_resp.status_code == 403


def test_get_user_groups(client: TestClient):
    token = get_auth_token(client, 4)
    client.post(
        "/api/groups",
        json={"name": "Group A"},
        headers={"Authorization": f"Bearer {token}"},
    )
    client.post(
        "/api/groups",
        json={"name": "Group B"},
        headers={"Authorization": f"Bearer {token}"},
    )

    response = client.get("/api/groups", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 2
