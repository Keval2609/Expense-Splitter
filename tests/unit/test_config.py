import pytest
from pydantic import ValidationError

from app.config import Settings


@pytest.mark.parametrize(
    "field,default,maximum",
    [
        ("AUTH_LOGIN_IP_LIMIT", 20, 1000),
        ("AUTH_LOGIN_IDENTITY_LIMIT", 5, 1000),
        ("AUTH_LOGIN_ACCOUNT_LIMIT", 15, 1000),
        ("AUTH_REGISTER_IP_LIMIT", 3, 1000),
        ("AUTH_RATE_LIMIT_MAX_KEYS", 10_000, 100_000),
    ],
)
def test_auth_limit_settings(field, default, maximum):
    assert getattr(Settings(_env_file=None), field) == default
    for value in (0, -1, maximum + 1):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **{field: value})


def test_settings_development_allows_default_secret():
    # Should not raise
    s = Settings(ENVIRONMENT="development", JWT_SECRET="secret")
    assert s.JWT_SECRET == "secret"


def test_settings_testing_allows_default_secret():
    # Should not raise
    s = Settings(ENVIRONMENT="testing", JWT_SECRET="secret")
    assert s.JWT_SECRET == "secret"


def test_settings_production_rejects_default_secret():
    with pytest.raises(ValidationError, match="Insecure default JWT_SECRET"):
        Settings(ENVIRONMENT="production", JWT_SECRET="secret")


def test_settings_production_allows_secure_secret():
    # Should not raise
    s = Settings(ENVIRONMENT="production", JWT_SECRET="very_secure_secret")
    assert s.JWT_SECRET == "very_secure_secret"
