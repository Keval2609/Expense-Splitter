from fastapi import status


def test_delete_expense_creates_reversal(
    client, db_session, user_token_headers, group_with_members
):
    group_id = group_with_members["id"]
    headers, user = user_token_headers

    # First create an expense
    payload = {
        "payer_id": user.id,
        "amount_minor": 1000,
        "split_type": "equal",
        "description": "Lunch",
        "spec": [user.id, group_with_members["members"][1].id],
    }
    res = client.post(
        f"/api/groups/{group_id}/expenses",
        json=payload,
        headers={**headers, "Idempotency-Key": "key-delete-1"},
    )
    assert res.status_code == status.HTTP_201_CREATED
    expense_id = res.json()["id"]

    # Delete the expense
    res_del = client.delete(
        f"/api/groups/{group_id}/expenses/{expense_id}", headers=headers
    )
    assert res_del.status_code == status.HTTP_200_OK
    data = res_del.json()
    assert data["kind"] == "reversal"
    assert data["reverses_id"] == expense_id
    assert data["amount_minor"] == 1000
    assert len(data["splits"]) == 2

    # Ensure idempotency / double delete prevention
    res_del2 = client.delete(
        f"/api/groups/{group_id}/expenses/{expense_id}", headers=headers
    )
    assert res_del2.status_code == status.HTTP_409_CONFLICT
    assert res_del2.json()["detail"] == "ALREADY_REVERSED"


def test_edit_expense_creates_reversal_and_new_expense(
    client, db_session, user_token_headers, group_with_members
):
    group_id = group_with_members["id"]
    headers, user = user_token_headers

    # First create an expense
    payload = {
        "payer_id": user.id,
        "amount_minor": 1000,
        "split_type": "equal",
        "description": "Lunch",
        "spec": [user.id, group_with_members["members"][1].id],
    }
    res = client.post(
        f"/api/groups/{group_id}/expenses",
        json=payload,
        headers={**headers, "Idempotency-Key": "key-edit-1"},
    )
    assert res.status_code == status.HTTP_201_CREATED
    expense_id = res.json()["id"]

    # Edit the expense
    new_payload = {
        "payer_id": user.id,
        "amount_minor": 2000,
        "split_type": "equal",
        "description": "Dinner",
        "spec": [user.id, group_with_members["members"][1].id],
    }
    res_edit = client.put(
        f"/api/groups/{group_id}/expenses/{expense_id}",
        json=new_payload,
        headers={**headers, "Idempotency-Key": "key-edit-2"},
    )
    assert res_edit.status_code == status.HTTP_200_OK
    data = res_edit.json()
    assert data["kind"] == "expense"
    assert data["amount_minor"] == 2000
    new_expense_id = data["id"]
    assert new_expense_id != expense_id

    # The list should contain the original, the reversal, and the new expense
    # We will just verify we can't edit the original again
    res_edit2 = client.put(
        f"/api/groups/{group_id}/expenses/{expense_id}",
        json=new_payload,
        headers={**headers, "Idempotency-Key": "key-edit-3"},
    )
    assert res_edit2.status_code == status.HTTP_409_CONFLICT
    assert res_edit2.json()["detail"] == "ALREADY_REVERSED"

    # Retry with same idempotency key and same payload (success)
    res_edit_retry = client.put(
        f"/api/groups/{group_id}/expenses/{expense_id}",
        json=new_payload,
        headers={**headers, "Idempotency-Key": "key-edit-2"},
    )
    assert res_edit_retry.status_code == status.HTTP_200_OK
    assert res_edit_retry.json()["id"] == new_expense_id

    # Retry with same idempotency key but different payload (conflict)
    different_payload = {**new_payload, "amount_minor": 3000}
    res_edit_diff = client.put(
        f"/api/groups/{group_id}/expenses/{expense_id}",
        json=different_payload,
        headers={**headers, "Idempotency-Key": "key-edit-2"},
    )
    assert res_edit_diff.status_code == status.HTTP_409_CONFLICT
    assert res_edit_diff.json()["detail"] == "IDEMPOTENCY_KEY_REUSED"


def test_expense_edit_delete_non_member(
    client, db_session, user_token_headers, group_with_members
):
    group_id = group_with_members["id"]
    headers, user = user_token_headers

    # First create an expense
    payload = {
        "payer_id": user.id,
        "amount_minor": 1000,
        "split_type": "equal",
        "description": "Lunch",
        "spec": [user.id, group_with_members["members"][1].id],
    }
    res = client.post(
        f"/api/groups/{group_id}/expenses",
        json=payload,
        headers={**headers, "Idempotency-Key": "key-auth-1"},
    )
    assert res.status_code == status.HTTP_201_CREATED
    expense_id = res.json()["id"]

    # Register and login a non-member
    client.post(
        "/api/users/register",
        json={"display_name": "Eve", "email": "eve@example.com", "password": "pass"},
    )
    eve_res = client.post(
        "/api/users/login", data={"username": "eve@example.com", "password": "pass"}
    )
    eve_token = eve_res.json()["access_token"]
    eve_headers = {"Authorization": f"Bearer {eve_token}"}

    # Try to edit
    res_edit = client.put(
        f"/api/groups/{group_id}/expenses/{expense_id}",
        json=payload,
        headers={**eve_headers, "Idempotency-Key": "key-auth-2"},
    )
    assert res_edit.status_code == status.HTTP_403_FORBIDDEN

    # Try to delete
    res_del = client.delete(
        f"/api/groups/{group_id}/expenses/{expense_id}",
        headers=eve_headers,
    )
    assert res_del.status_code == status.HTTP_403_FORBIDDEN
