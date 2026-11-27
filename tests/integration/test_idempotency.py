from fastapi import status

from app.models.settlement import Settlement


def expense_payload(user_id: int, amount_minor: int = 100) -> dict:
    return {
        "payer_id": user_id,
        "amount_minor": amount_minor,
        "split_type": "equal",
        "description": "Idempotency expense",
        "spec": [user_id],
    }


def test_expense_create_and_edit_keys_are_scoped(
    client, user_token_headers, group_with_members
):
    headers, user = user_token_headers
    group_id = group_with_members["id"]
    key = "shared-key"
    original = client.post(
        f"/api/groups/{group_id}/expenses",
        json=expense_payload(user.id),
        headers={**headers, "Idempotency-Key": key},
    )
    assert original.status_code == status.HTTP_201_CREATED

    edited = client.put(
        f"/api/groups/{group_id}/expenses/{original.json()['id']}",
        json=expense_payload(user.id, amount_minor=200),
        headers={**headers, "Idempotency-Key": key},
    )
    assert edited.status_code == status.HTTP_200_OK
    assert edited.json()["id"] != original.json()["id"]


def test_settlement_idempotency_rejects_changed_payload_and_legacy_replays(
    client, db_session, user_token_headers, group_with_members
):
    headers, user = user_token_headers
    group_id = group_with_members["id"]
    receiver_id = group_with_members["members"][1].id
    key = "settlement-key"
    payload = {"to_user": receiver_id, "amount_minor": 50}

    created = client.post(
        f"/api/groups/{group_id}/settlements",
        json=payload,
        headers={**headers, "Idempotency-Key": key},
    )
    assert created.status_code == status.HTTP_201_CREATED
    replay = client.post(
        f"/api/groups/{group_id}/settlements",
        json=payload,
        headers={**headers, "Idempotency-Key": key},
    )
    assert replay.status_code == status.HTTP_200_OK
    assert replay.json()["id"] == created.json()["id"]

    changed = client.post(
        f"/api/groups/{group_id}/settlements",
        json={**payload, "amount_minor": 60},
        headers={**headers, "Idempotency-Key": key},
    )
    assert changed.status_code == status.HTTP_409_CONFLICT
    assert changed.json()["detail"] == "IDEMPOTENCY_KEY_REUSED"

    db_session.add(
        Settlement(
            group_id=group_id,
            from_user=user.id,
            to_user=receiver_id,
            amount_minor=25,
            idempotency_key="legacy-key",
            request_hash=None,
        )
    )
    db_session.commit()
    legacy = client.post(
        f"/api/groups/{group_id}/settlements",
        json={"to_user": receiver_id, "amount_minor": 25},
        headers={**headers, "Idempotency-Key": "legacy-key"},
    )
    assert legacy.status_code == status.HTTP_409_CONFLICT
    assert legacy.json()["detail"] == "IDEMPOTENCY_KEY_REUSED"


def test_settlement_amount_must_be_positive(
    client, user_token_headers, group_with_members
):
    headers, _ = user_token_headers
    group_id = group_with_members["id"]
    receiver_id = group_with_members["members"][1].id
    response = client.post(
        f"/api/groups/{group_id}/settlements",
        json={"to_user": receiver_id, "amount_minor": 0},
        headers={**headers, "Idempotency-Key": "invalid-settlement"},
    )
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_settlement_keys_are_scoped_to_the_sender(
    client, user_token_headers, group_with_members
):
    headers, user = user_token_headers
    group_id = group_with_members["id"]
    other_user_id = group_with_members["members"][1].id
    other_headers = group_with_members["member_headers"][1]
    key = "same-key-different-senders"

    first = client.post(
        f"/api/groups/{group_id}/settlements",
        json={"to_user": other_user_id, "amount_minor": 25},
        headers={**headers, "Idempotency-Key": key},
    )
    second = client.post(
        f"/api/groups/{group_id}/settlements",
        json={"to_user": user.id, "amount_minor": 25},
        headers={**other_headers, "Idempotency-Key": key},
    )
    assert first.status_code == status.HTTP_201_CREATED
    assert second.status_code == status.HTTP_201_CREATED
    assert first.json()["id"] != second.json()["id"]
