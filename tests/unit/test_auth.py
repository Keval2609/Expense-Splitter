import pytest

from app.services.auth import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_password_hashing():
    password = "supersecret"
    hashed = hash_password(password)
    assert hashed != password
    assert verify_password(password, hashed)
    assert not verify_password("wrong", hashed)


def test_jwt_creation_and_decoding():
    token = create_access_token({"sub": "123"})
    payload = decode_access_token(token)
    assert payload["sub"] == "123"


@pytest.mark.parametrize("subject", ["not-a-user-id", "", "1.5", str(2**63), None])
def test_malformed_token_subject_returns_unauthorized(client, subject):
    token = create_access_token({"sub": subject})
    response = client.get("/api/users/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
