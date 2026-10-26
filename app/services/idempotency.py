import hashlib
import json
from typing import Any, Protocol

from fastapi import HTTPException, Response, status


class IdempotentRecord(Protocol):
    request_hash: str | None


def fingerprint(payload: Any) -> str:
    canonical_payload = json.dumps(
        payload, default=str, separators=(",", ":"), sort_keys=True
    )
    return hashlib.sha256(canonical_payload.encode()).hexdigest()


def replay_or_conflict(
    existing: IdempotentRecord | None,
    request_hash: str,
    response: Response,
) -> IdempotentRecord | None:
    if existing is None:
        return None
    if existing.request_hash != request_hash:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="IDEMPOTENCY_KEY_REUSED",
        )

    response.status_code = status.HTTP_200_OK
    return existing
