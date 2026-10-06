def test_create_expense_success(client, db_session):
    # Setup: create user and get token
    client.post(
        "/api/users/register",
        json={
            "display_name": "Alice",
            "email": "alice@example.com",
            "password": "pass",
        },
    )
    res = client.post(
        "/api/users/login", data={"username": "alice@example.com", "password": "pass"}
    )
    alice_token = res.json()["access_token"]
    alice_id = client.get(
        "/api/users/me", headers={"Authorization": f"Bearer {alice_token}"}
    ).json()["id"]

    # Setup: create group and add a member
    headers = {"Authorization": f"Bearer {alice_token}"}
    group_res = client.post("/api/groups", json={"name": "Trip"}, headers=headers)
    group_id = group_res.json()["id"]

    # Add second user (assume test_user is 1, second user is 2 - need to create second user)
    client.post(
        "/api/users/register",
        json={"display_name": "Bob", "email": "bob@example.com", "password": "pass"},
    )
    res = client.post(
        "/api/users/login", data={"username": "bob@example.com", "password": "pass"}
    )
    bob_token = res.json()["access_token"]

    client.post(
        f"/api/groups/{group_id}/members",
        json={"email": "bob@example.com"},
        headers=headers,
    )
    bob_id = client.get(
        "/api/users/me", headers={"Authorization": f"Bearer {bob_token}"}
    ).json()["id"]

    # Create expense
    exp_payload = {
        "payer_id": alice_id,
        "amount_minor": 1000,
        "split_type": "equal",
        "description": "Dinner",
        "spec": [alice_id, bob_id],
    }
    exp_headers = {**headers, "Idempotency-Key": "key-123"}

    res = client.post(
        f"/api/groups/{group_id}/expenses", json=exp_payload, headers=exp_headers
    )
    assert res.status_code == 201
    data = res.json()
    assert data["amount_minor"] == 1000
    assert len(data["splits"]) == 2


def test_create_expense_idempotency(client, db_session):
    # Setup: create user and get token
    client.post(
        "/api/users/register",
        json={
            "display_name": "Charlie",
            "email": "charlie@example.com",
            "password": "pass",
        },
    )
    res = client.post(
        "/api/users/login", data={"username": "charlie@example.com", "password": "pass"}
    )
    charlie_token = res.json()["access_token"]
    charlie_id = client.get(
        "/api/users/me", headers={"Authorization": f"Bearer {charlie_token}"}
    ).json()["id"]

    # setup group
    headers = {"Authorization": f"Bearer {charlie_token}"}
    group_res = client.post("/api/groups", json={"name": "Trip2"}, headers=headers)
    group_id = group_res.json()["id"]

    exp_payload = {
        "payer_id": charlie_id,
        "amount_minor": 500,
        "split_type": "equal",
        "description": "Snacks",
        "spec": [charlie_id],
    }
    exp_headers = {**headers, "Idempotency-Key": "key-456"}

    # First request
    res1 = client.post(
        f"/api/groups/{group_id}/expenses", json=exp_payload, headers=exp_headers
    )
    assert res1.status_code == 201

    # Second request with same idempotency key
    res2 = client.post(
        f"/api/groups/{group_id}/expenses", json=exp_payload, headers=exp_headers
    )
    assert res2.status_code == 200  # Notice 200 instead of 201 for duplicate
    assert res1.json()["id"] == res2.json()["id"]


def test_create_expense_non_member(client, db_session):
    # Setup: create user and get token
    client.post(
        "/api/users/register",
        json={"display_name": "Dave", "email": "dave@example.com", "password": "pass"},
    )
    res = client.post(
        "/api/users/login", data={"username": "dave@example.com", "password": "pass"}
    )
    dave_token = res.json()["access_token"]
    dave_id = client.get(
        "/api/users/me", headers={"Authorization": f"Bearer {dave_token}"}
    ).json()["id"]

    headers = {"Authorization": f"Bearer {dave_token}"}
    group_res = client.post("/api/groups", json={"name": "Trip3"}, headers=headers)
    group_id = group_res.json()["id"]

    # Try to split with a non-member (id 999)
    exp_payload = {
        "payer_id": dave_id,
        "amount_minor": 500,
        "split_type": "equal",
        "description": "Snacks",
        "spec": [dave_id, 999],
    }
    exp_headers = {**headers, "Idempotency-Key": "key-789"}

    res = client.post(
        f"/api/groups/{group_id}/expenses", json=exp_payload, headers=exp_headers
    )
    assert res.status_code == 400
    assert "not members" in res.json()["detail"].lower()


def test_create_expense_negative_amount(client, db_session):
    client.post(
        "/api/users/register",
        json={"display_name": "Eve", "email": "eve2@example.com", "password": "pass"},
    )
    res = client.post(
        "/api/users/login", data={"username": "eve2@example.com", "password": "pass"}
    )
    eve_token = res.json()["access_token"]
    eve_id = client.get(
        "/api/users/me", headers={"Authorization": f"Bearer {eve_token}"}
    ).json()["id"]

    headers = {"Authorization": f"Bearer {eve_token}"}
    group_res = client.post("/api/groups", json={"name": "Trip4"}, headers=headers)
    group_id = group_res.json()["id"]

    exp_payload = {
        "payer_id": eve_id,
        "amount_minor": -500,
        "split_type": "equal",
        "description": "Negative",
        "spec": [eve_id],
    }
    exp_headers = {**headers, "Idempotency-Key": "key-negative"}

    res = client.post(
        f"/api/groups/{group_id}/expenses", json=exp_payload, headers=exp_headers
    )
    # Pydantic validation should catch this
    assert res.status_code == 422

