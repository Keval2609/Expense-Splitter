from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str = "postgresql://postgres:postgres@db:5432/expense_splitter"
    TEST_DATABASE_URL: str | None = None
    JWT_SECRET: str = "secret"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    ENVIRONMENT: str = "development"
    AUTH_LOGIN_IP_LIMIT: int = Field(default=20, ge=1, le=1000)
    AUTH_LOGIN_IDENTITY_LIMIT: int = Field(default=5, ge=1, le=1000)
    AUTH_LOGIN_ACCOUNT_LIMIT: int = Field(default=15, ge=1, le=1000)
    AUTH_REGISTER_IP_LIMIT: int = Field(default=3, ge=1, le=1000)
    AUTH_RATE_LIMIT_MAX_KEYS: int = Field(default=10_000, ge=1, le=100_000)

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    @model_validator(mode="after")
    def validate_jwt_secret(self):
        if (
            self.ENVIRONMENT not in ("development", "testing")
            and self.JWT_SECRET == "secret"
        ):
            raise ValueError(
                "Insecure default JWT_SECRET is not allowed outside development/testing environments."
            )
        return self


settings = Settings()
