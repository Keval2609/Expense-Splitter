from fastapi import status


def test_balances_sum_to_zero(
    client, db_session, user_token_headers, group_with_members
):
    group_id = group_with_members["id"]
    headers, user = user_token_headers
    member1 = user.id
    member2 = group_with_members["members"][1].id

    # 1. Create Expense
    res = client.post(
        f"/api/groups/{group_id}/expenses",
        json={
            "payer_id": member1,
            "amount_minor": 1000,
            "split_type": "equal",
            "description": "L",
            "spec": [member1, member2],
        },
        headers={**headers, "Idempotency-Key": "key-exp-1"},
    )
    assert res.status_code == status.HTTP_201_CREATED

    # 2. Add Settlement
    member2_headers = group_with_members["member_headers"][1]
    res = client.post(
        f"/api/groups/{group_id}/settlements",
        json={"to_user": member1, "amount_minor": 500},
        headers={**member2_headers, "Idempotency-Key": "key-set-1"},
    )
    assert res.status_code == status.HTTP_201_CREATED

    # 3. Check balances sum to zero
    res = client.get(f"/api/groups/{group_id}/balances", headers=headers)
    assert res.status_code == status.HTTP_200_OK
    balances = res.json()
    assert sum(b["net_balance"] for b in balances) == 0

    # Member 1 paid 1000, owed 500. Net +500. Got settled 500. Net 0.
    member1_bal = next(b["net_balance"] for b in balances if b["user_id"] == member1)
    member2_bal = next(b["net_balance"] for b in balances if b["user_id"] == member2)
    assert member1_bal == 0
    assert member2_bal == 0


def test_pairwise_balances_between_users(
    client, db_session, user_token_headers, group_with_members
):
    import uuid

    headers, user = user_token_headers
    group_id = group_with_members["id"]
    member1 = user.id
    member2 = group_with_members["members"][1].id

    # Add 3rd member
    m3_res = client.post(
        "/api/users/register",
        json={
            "email": f"m3_{uuid.uuid4()}@example.com",
            "password": "password",
            "display_name": "Member 3",
        },
    )
    m3_data = m3_res.json()
    m3_id = m3_data["id"]
    client.post(
        f"/api/groups/{group_id}/members",
        json={"user_id": m3_id},
        headers=headers,
    )

    # 1. Member 1 pays 3000 split equally among member1, member2, m3 (1000 each)
    client.post(
        f"/api/groups/{group_id}/expenses",
        json={
            "payer_id": member1,
            "amount_minor": 3000,
            "split_type": "equal",
            "description": "Team Dinner",
            "spec": [member1, member2, m3_id],
        },
        headers={**headers, "Idempotency-Key": "pairwise-exp-1"},
    )

    # 2. Member 2 settles 400 to Member 1
    m2_headers = group_with_members["member_headers"][1]
    client.post(
        f"/api/groups/{group_id}/settlements",
        json={"to_user": member1, "amount_minor": 400},
        headers={**m2_headers, "Idempotency-Key": "pairwise-set-1"},
    )

    # 3. Check pairwise balances
    res = client.get(f"/api/groups/{group_id}/balances/pairwise", headers=headers)
    assert res.status_code == status.HTTP_200_OK
    pairwise = res.json()

    # Member 2 owes Member 1: 1000 - 400 = 600
    p1_2 = next(
        p for p in pairwise if p["user_id"] == member1 and p["other_user_id"] == member2
    )
    assert p1_2["net_amount_minor"] == 600

    # Member 3 owes Member 1: 1000
    p1_3 = next(
        p for p in pairwise if p["user_id"] == member1 and p["other_user_id"] == m3_id
    )
    assert p1_3["net_amount_minor"] == 1000
