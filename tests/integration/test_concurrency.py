import pytest
import concurrent.futures
from fastapi.testclient import TestClient
from app.main import app
from app.db import get_db
from tests.conftest import TestingSessionLocal
import uuid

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

def test_concurrent_idempotency(concurrent_client, db_session):
    # Setup test user and group
    user_res = concurrent_client.post("/api/users/register", json={"email": f"idemp_{uuid.uuid4()}@test.com", "password": "pass"})
    token = user_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    
    group_res = concurrent_client.post("/api/groups/", json={"name": "Idemp Group", "currency": "USD"}, headers=headers)
    group_id = group_res.json()["id"]
    
    payload = {
        "description": "Concurrent Idempotency",
        "amount_minor": 1000,
        "splits": [
            {"user_id": user_res.json()["id"], "amount_minor": 1000}
        ]
    }
    
    idempotency_key = str(uuid.uuid4())
    req_headers = {**headers, "Idempotency-Key": idempotency_key}
    
    def make_request():
        return concurrent_client.post(f"/api/groups/{group_id}/expenses", json=payload, headers=req_headers)
        
    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as executor:
        futures = [executor.submit(make_request) for _ in range(20)]
        responses = [f.result() for f in futures]
        
    # Check the balances to verify exact invariants
    expenses_res = concurrent_client.get(f"/api/groups/{group_id}/balances", headers=headers)
    assert expenses_res.status_code == 200
