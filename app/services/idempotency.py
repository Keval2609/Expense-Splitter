import hashlib
import json
from typing import Any, Protocol, TypeVar

from fastapi import Response, status

from app.errors import SplitterError


class IdempotentRecord(Protocol):
    request_hash: str | None


RecordT = TypeVar("RecordT", bound=IdempotentRecord)


def fingerprint(payload: Any) -> str:
    canonical_payload = json.dumps(
        payload, default=str, separators=(",", ":"), sort_keys=True
    )
    return hashlib.sha256(canonical_payload.encode()).hexdigest()


def replay_or_conflict(
    existing: RecordT | None,
    request_hash: str,
    response: Response,
) -> RecordT | None:
    if existing is None:
        return None
    if existing.request_hash != request_hash:
        raise SplitterError(
            code="IDEMPOTENCY_KEY_REUSED",
            message="IDEMPOTENCY_KEY_REUSED",
            status_code=status.HTTP_409_CONFLICT,
        )

    response.status_code = status.HTTP_200_OK
    return existing
