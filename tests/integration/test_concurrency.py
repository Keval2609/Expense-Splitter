import concurrent.futures
import uuid
from threading import Barrier

import pytest
from fastapi.testclient import TestClient

from app.db import get_db
from app.main import app
from app.models.user import User
from tests.conftest import TestingSessionLocal


# Override get_db to provide a fresh, independent session for each concurrent request
def override_get_db_concurrent():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def concurrent_client():
    app.dependency_overrides[get_db] = override_get_db_concurrent
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def assert_registered(response):
    assert response.status_code in (200, 201), response.text
    data = response.json()
    assert "access_token" in data, data
    assert "id" in data, data
    return data


def test_concurrent_duplicate_registration(concurrent_client, db_session, monkeypatch):
    from app.api.endpoints import users

    registrations_ready = Barrier(2)
    original_hash_password = users.hash_password

    def hash_after_both_prechecks(password):
        registrations_ready.wait(timeout=10)
        return original_hash_password(password)

    monkeypatch.setattr(users, "hash_password", hash_after_both_prechecks)
    email = f"registration_{uuid.uuid4().hex}@example.com"
    payload = {"email": email, "display_name": "Concurrent user", "password": "pass"}
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(concurrent_client.post, "/api/users/register", json=payload)
            for _ in range(2)
        ]
        responses = [future.result() for future in futures]

    assert sorted(response.status_code for response in responses) == [201, 400]
    duplicate = next(response for response in responses if response.status_code == 400)
    assert duplicate.json()["detail"] == "User with this email already exists"
    assert db_session.query(User).filter(User.email == email).count() == 1


def test_concurrent_idempotency(concurrent_client, db_session):
    # Setup test user and group
    user = assert_registered(
        concurrent_client.post(
            "/api/users/register",
            json={
                "email": f"idemp_{uuid.uuid4()}@test.com",
                "password": "pass",
                "display_name": "Idemp User",
            },
        )
    )
    token = user["access_token"]
    user_id = user["id"]
    headers = {"Authorization": f"Bearer {token}"}

    group_res = concurrent_client.post(
        "/api/groups/", json={"name": "Idemp Group", "currency": "USD"}, headers=headers
    )
    group_id = group_res.json()["id"]

    payload = {
        "payer_id": user_id,
        "amount_minor": 1000,
        "split_type": "equal",
        "description": "Concurrent Idempotency",
        "spec": [user_id],
    }

    idempotency_key = str(uuid.uuid4())
    req_headers = {**headers, "Idempotency-Key": idempotency_key}

    def make_request():
        return concurrent_client.post(
            f"/api/groups/{group_id}/expenses", json=payload, headers=req_headers
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as executor:
        futures = [executor.submit(make_request) for _ in range(20)]
        responses = [f.result() for f in futures]

    status_codes = [r.status_code for r in responses]
    assert status_codes.count(201) == 1
    assert status_codes.count(200) == 19

    # Check that only one expense row was persisted
    expenses_list = concurrent_client.get(
        f"/api/groups/{group_id}/expenses", headers=headers
    )
    assert expenses_list.status_code == 200
    assert len(expenses_list.json()) == 1

    bal_res = concurrent_client.get(f"/api/groups/{group_id}/balances", headers=headers)
    assert bal_res.status_code == 200


def test_concurrent_idempotency_different_payload_conflict(concurrent_client):
    user = assert_registered(
        concurrent_client.post(
            "/api/users/register",
            json={
                "email": f"conflict_{uuid.uuid4()}@test.com",
                "password": "pass",
                "display_name": "Conflict User",
            },
        )
    )
    token = user["access_token"]
    user_id = user["id"]
    headers = {"Authorization": f"Bearer {token}"}

    group_res = concurrent_client.post(
        "/api/groups", json={"name": "Conflict Group"}, headers=headers
    )
    group_id = group_res.json()["id"]

    idempotency_key = str(uuid.uuid4())
    req_headers = {**headers, "Idempotency-Key": idempotency_key}

    def post_with_amount(amount: int):
        payload = {
            "payer_id": user_id,
            "amount_minor": amount,
            "split_type": "equal",
            "description": f"Amount {amount}",
            "spec": [user_id],
        }
        return concurrent_client.post(
            f"/api/groups/{group_id}/expenses", json=payload, headers=req_headers
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        f1 = executor.submit(post_with_amount, 1000)
        f2 = executor.submit(post_with_amount, 2000)
        responses = [f1.result(), f2.result()]

    codes = sorted(r.status_code for r in responses)
    assert codes == [201, 409]
    conflict_res = next(r for r in responses if r.status_code == 409)
    assert conflict_res.json()["code"] == "IDEMPOTENCY_KEY_REUSED"

    expenses_list = concurrent_client.get(
        f"/api/groups/{group_id}/expenses", headers=headers
    )
    assert len(expenses_list.json()) == 1


def test_concurrent_expenses(concurrent_client):
    user = assert_registered(
        concurrent_client.post(
            "/api/users/register",
            json={
                "email": f"conc_{uuid.uuid4()}@test.com",
                "password": "pass",
                "display_name": "Conc User",
            },
        )
    )
    token = user["access_token"]
    user_id = user["id"]
    headers = {"Authorization": f"Bearer {token}"}

    group_res = concurrent_client.post(
        "/api/groups/",
        json={"name": "Concurrent Group", "currency": "USD"},
        headers=headers,
    )
    group_id = group_res.json()["id"]

    def post_expense(i):
        payload = {
            "payer_id": user_id,
            "amount_minor": 100,
            "split_type": "equal",
            "description": f"Expense {i}",
            "spec": [user_id],
        }
        req_headers = {**headers, "Idempotency-Key": str(uuid.uuid4())}
        return concurrent_client.post(
            f"/api/groups/{group_id}/expenses", json=payload, headers=req_headers
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
        futures = [executor.submit(post_expense, i) for i in range(50)]
        responses = [f.result() for f in futures]

    for r in responses:
        assert r.status_code in (200, 201), r.text

    bal_res = concurrent_client.get(f"/api/groups/{group_id}/balances", headers=headers)
    assert bal_res.status_code == 200
    balances = bal_res.json()
    assert sum(b["net_balance"] for b in balances) == 0


def test_interleaved_expenses_and_settlements(concurrent_client):
    u1 = assert_registered(
        concurrent_client.post(
            "/api/users/register",
            json={
                "email": f"u1_{uuid.uuid4()}@test.com",
                "password": "pass",
                "display_name": "U1",
            },
        )
    )
    u2 = assert_registered(
        concurrent_client.post(
            "/api/users/register",
            json={
                "email": f"u2_{uuid.uuid4()}@test.com",
                "password": "pass",
                "display_name": "U2",
            },
        )
    )
    headers = {"Authorization": f"Bearer {u1['access_token']}"}

    group = concurrent_client.post(
        "/api/groups/",
        json={"name": "Interleave Group", "currency": "USD"},
        headers=headers,
    ).json()
    group_id = group["id"]

    concurrent_client.post(
        f"/api/groups/{group_id}/members",
        json={"user_id": u2["id"]},
        headers=headers,
    )

    def run_worker(action_type):
        if action_type == "expense":
            payload = {
                "payer_id": u1["id"],
                "amount_minor": 100,
                "split_type": "equal",
                "description": "Shared expense",
                "spec": [u1["id"], u2["id"]],
            }
            return concurrent_client.post(
                f"/api/groups/{group_id}/expenses",
                json=payload,
                headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
            )
        else:
            payload = {"to_user": u1["id"], "amount_minor": 50}
            return concurrent_client.post(
                f"/api/groups/{group_id}/settlements",
                json=payload,
                headers={
                    "Authorization": f"Bearer {u2['access_token']}",
                    "Idempotency-Key": str(uuid.uuid4()),
                },
            )

    actions = ["expense"] * 25 + ["settlement"] * 25
    import random

    random.shuffle(actions)

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
        futures = [executor.submit(run_worker, action) for action in actions]
        [f.result() for f in futures]

    bal_res = concurrent_client.get(f"/api/groups/{group_id}/balances", headers=headers)
    balances = bal_res.json()
    assert sum(b["net_balance"] for b in balances) == 0
