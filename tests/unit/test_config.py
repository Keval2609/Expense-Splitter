import pytest
from pydantic import ValidationError

from app.config import Settings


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
