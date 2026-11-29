from hashlib import sha256

from fastapi import Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordRequestForm

from app.config import settings
from app.services.rate_limit import LimiterCapacity, LimitExceeded, Rule


def _client_host(request: Request) -> str:
    # Uvicorn must trust only our proxy; never expose its trust-all configuration publicly.
    if request.client is None:
        raise HTTPException(
            503, "Authentication temporarily unavailable", headers={"Retry-After": "1"}
        )
    return request.client.host


def _check(request: Request, rules: list[Rule]) -> None:
    try:
        request.app.state.auth_limiter.check(rules)
    except LimitExceeded as error:
        raise HTTPException(
            429, "Too many requests", headers={"Retry-After": str(error.retry_after)}
        ) from error
    except LimiterCapacity as error:
        raise HTTPException(
            503, "Authentication temporarily unavailable", headers={"Retry-After": "1"}
        ) from error


def limit_registration(request: Request) -> None:
    host = _client_host(request)
    _check(
        request, [Rule(f"register:ip:{host}", settings.AUTH_REGISTER_IP_LIMIT, 3600)]
    )


def limit_login(
    request: Request, form_data: OAuth2PasswordRequestForm = Depends()
) -> None:
    host = _client_host(request)
    identity = sha256(form_data.username.strip().lower().encode("utf-8")).hexdigest()
    _check(
        request,
        [
            Rule(f"login:ip:{host}", settings.AUTH_LOGIN_IP_LIMIT, 60),
            Rule(f"login:identity:{identity}", settings.AUTH_LOGIN_ACCOUNT_LIMIT, 60),
            Rule(
                f"login:pair:{host}:{identity}", settings.AUTH_LOGIN_IDENTITY_LIMIT, 60
            ),
        ],
    )
