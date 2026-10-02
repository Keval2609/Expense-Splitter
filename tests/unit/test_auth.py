import pytest
from app.services.auth import hash_password, verify_password, create_access_token, decode_access_token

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
