from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.models.user import User
from app.services.rate_limit import Rule, SlidingWindowLimiter


def register(client, email="limited@example.com"):
    return client.post(
        "/api/users/register",
        json={"email": email, "password": "password123", "display_name": "Test"},
    )


def login(client, email="limited@example.com", password="wrong"):
    return client.post(
        "/api/users/login", data={"username": email, "password": password}
    )


def test_login_normalization_and_short_circuit(client, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_LOGIN_IDENTITY_LIMIT", 2)
    token = register(client).json()["access_token"]
    assert login(client, password="password123").status_code == 200
    assert login(client).status_code == 401
    with patch("app.api.endpoints.users.verify_password") as verify:
        response = login(client, " LIMITED@EXAMPLE.COM ")
    verify.assert_not_called()
    assert response.status_code == 429
    assert response.json() == {"detail": "Too many requests"}
    assert 1 <= int(response.headers["Retry-After"]) <= 60
    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 200
    assert (
        client.get(
            "/api/users/me", headers={"Authorization": f"Bearer {token}"}
        ).status_code
        == 200
    )


def test_unknown_accounts_and_forwarding_headers_cannot_bypass_ip_limit(
    client, monkeypatch
):
    monkeypatch.setattr(settings, "AUTH_LOGIN_IP_LIMIT", 2)
    assert login(client, "one@example.com").status_code == 401
    assert login(client, "two@example.com").status_code == 401
    response = client.post(
        "/api/users/login",
        data={"username": "three@example.com", "password": "wrong"},
        headers={
            "X-Forwarded-For": "198.51.100.1",
            "X-Real-IP": "198.51.100.2",
            "Forwarded": "for=198.51.100.3",
        },
    )
    assert response.status_code == 429
    with TestClient(app, client=("198.51.100.4", 50000)) as other:
        assert login(other).status_code == 401


def test_registration_counts_duplicates_and_blocks_before_hashing(client, db_session):
    assert register(client).status_code == 201
    assert register(client).status_code == 400
    assert register(client).status_code == 400
    with patch("app.api.endpoints.users.hash_password") as hash_password:
        response = register(client, "blocked@example.com")
    hash_password.assert_not_called()
    assert response.status_code == 429
    assert response.json() == {"detail": "Too many requests"}
    assert 1 <= int(response.headers["Retry-After"]) <= 3600
    assert db_session.query(User).count() == 1
    assert login(client, password="password123").status_code == 200


@pytest.mark.parametrize("route", ["login", "register"])
def test_capacity_rejection_skips_password_work(client, monkeypatch, route):
    limiter = SlidingWindowLimiter(1)
    limiter.check([Rule("occupied", 1, 3600)])
    monkeypatch.setattr(app.state, "auth_limiter", limiter)
    with (
        patch("app.api.endpoints.users.hash_password") as hashing,
        patch("app.api.endpoints.users.verify_password") as verify,
    ):
        response = login(client) if route == "login" else register(client)
    assert response.status_code == 503
    assert response.json() == {"detail": "Authentication temporarily unavailable"}
    assert response.headers["Retry-After"] == "1"
    hashing.assert_not_called()
    verify.assert_not_called()


def test_login_recovers_when_window_expires(client, monkeypatch):
    now = [0.0]
    monkeypatch.setattr(
        app.state, "auth_limiter", SlidingWindowLimiter(10, clock=lambda: now[0])
    )
    monkeypatch.setattr(settings, "AUTH_LOGIN_IDENTITY_LIMIT", 1)
    assert login(client).status_code == 401
    now[0] = 10.1
    response = login(client)
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "50"
    now[0] = 60
    assert login(client).status_code == 401


def test_account_limit_follows_normalized_email_across_ips(client, monkeypatch):
    now = [0.0]
    monkeypatch.setattr(
        app.state, "auth_limiter", SlidingWindowLimiter(100, clock=lambda: now[0])
    )
    monkeypatch.setattr(settings, "AUTH_LOGIN_ACCOUNT_LIMIT", 3)
    assert register(client).status_code == 201
    for i in range(3):
        with TestClient(app, client=(f"198.51.100.{i + 1}", 50000)) as source:
            assert login(source).status_code == 401
    with TestClient(app, client=("198.51.100.10", 50000)) as source:
        with patch(
            "app.api.endpoints.users.verify_password", return_value=False
        ) as verify:
            response = login(source, " LIMITED@EXAMPLE.COM ")
        assert response.status_code == 429
        assert response.headers["Retry-After"] == "60"
        verify.assert_not_called()
        assert login(source, "other@example.com").status_code == 401
        now[0] = 60
        assert login(source, password="password123").status_code == 200


def test_login_openapi_stays_form_based():
    schema = app.openapi()["paths"]["/api/users/login"]["post"]
    assert "application/x-www-form-urlencoded" in schema["requestBody"]["content"]
    assert "429" in schema["responses"]
