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
