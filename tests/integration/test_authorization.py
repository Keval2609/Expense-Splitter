import uuid


def _register_and_headers(client, email: str, name: str) -> tuple[int, dict[str, str]]:
    res = client.post(
        "/api/users/register",
        json={"display_name": name, "email": email, "password": "pass"},
    )
    assert res.status_code == 201, res.text
    data = res.json()
    return data["id"], {"Authorization": f"Bearer {data['access_token']}"}


def test_group_authorization_matrix(client):
    admin_id, admin_headers = _register_and_headers(
        client, f"admin_{uuid.uuid4()}@example.com", "Admin"
    )
    member_id, member_headers = _register_and_headers(
        client, f"member_{uuid.uuid4()}@example.com", "Member"
    )
    outsider_id, outsider_headers = _register_and_headers(
        client, f"outsider_{uuid.uuid4()}@example.com", "Outsider"
    )

    group_res = client.post(
        "/api/groups", json={"name": "Authz Group"}, headers=admin_headers
    )
    assert group_res.status_code == 201
    group_id = group_res.json()["id"]

    # Add regular member
    add_res = client.post(
        f"/api/groups/{group_id}/members",
        json={"user_id": member_id, "role": "member"},
        headers=admin_headers,
    )
    assert add_res.status_code == 201

    # Ordinary member cannot add members
    non_admin_add = client.post(
        f"/api/groups/{group_id}/members",
        json={"user_id": outsider_id, "role": "member"},
        headers=member_headers,
    )
    assert non_admin_add.status_code == 403

    # Create an expense as admin
    exp_res = client.post(
        f"/api/groups/{group_id}/expenses",
        json={
            "payer_id": admin_id,
            "amount_minor": 1000,
            "split_type": "equal",
            "description": "Dinner",
            "spec": [admin_id, member_id],
        },
        headers={**admin_headers, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert exp_res.status_code == 201
    expense_id = exp_res.json()["id"]

    # Outsider is blocked from all group-scoped endpoints
    assert (
        client.get(f"/api/groups/{group_id}", headers=outsider_headers).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/groups/{group_id}/expenses", headers=outsider_headers
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/groups/{group_id}/balances", headers=outsider_headers
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/groups/{group_id}/balances/pairwise", headers=outsider_headers
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/groups/{group_id}/settlements", headers=outsider_headers
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/groups/{group_id}/simplify", headers=outsider_headers
        ).status_code
        == 403
    )

    assert (
        client.post(
            f"/api/groups/{group_id}/expenses",
            json={
                "payer_id": outsider_id,
                "amount_minor": 500,
                "split_type": "equal",
                "description": "Hack",
                "spec": [outsider_id],
            },
            headers={**outsider_headers, "Idempotency-Key": str(uuid.uuid4())},
        ).status_code
        == 403
    )
    assert (
        client.put(
            f"/api/groups/{group_id}/expenses/{expense_id}",
            json={
                "payer_id": admin_id,
                "amount_minor": 500,
                "split_type": "equal",
                "description": "Edit",
                "spec": [admin_id, member_id],
            },
            headers={**outsider_headers, "Idempotency-Key": str(uuid.uuid4())},
        ).status_code
        == 403
    )
    assert (
        client.delete(
            f"/api/groups/{group_id}/expenses/{expense_id}",
            headers=outsider_headers,
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/groups/{group_id}/settlements",
            json={"to_user": admin_id, "amount_minor": 100},
            headers={**outsider_headers, "Idempotency-Key": str(uuid.uuid4())},
        ).status_code
        == 403
    )

    # Non-member payer or settlement receiver is rejected
    assert (
        client.post(
            f"/api/groups/{group_id}/expenses",
            json={
                "payer_id": outsider_id,
                "amount_minor": 500,
                "split_type": "equal",
                "description": "Invalid payer",
                "spec": [admin_id],
            },
            headers={**admin_headers, "Idempotency-Key": str(uuid.uuid4())},
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/groups/{group_id}/settlements",
            json={"to_user": outsider_id, "amount_minor": 100},
            headers={**member_headers, "Idempotency-Key": str(uuid.uuid4())},
        ).status_code
        == 400
    )


def test_invalid_group_role_and_canonical_email_and_simplify_optimal(client):
    raw_email = f"  MixedCase_{uuid.uuid4()}@Example.COM  "
    user_id, headers = _register_and_headers(client, raw_email, "Case User")

    # Login with normalized email works
    login_res = client.post(
        "/api/users/login",
        data={"username": raw_email.strip().upper(), "password": "pass"},
    )
    assert login_res.status_code == 200

    group_res = client.post("/api/groups", json={"name": "Role Group"}, headers=headers)
    group_id = group_res.json()["id"]

    # Invalid role is rejected by GroupRole enum
    bad_role = client.post(
        f"/api/groups/{group_id}/members",
        json={"user_id": user_id, "role": "superadmin"},
        headers=headers,
    )
    assert bad_role.status_code == 422

    # Simplify returns optimal flag
    simplify_res = client.get(f"/api/groups/{group_id}/simplify", headers=headers)
    assert simplify_res.status_code == 200
    assert simplify_res.json() == {"method": "exact", "optimal": True, "transfers": []}
