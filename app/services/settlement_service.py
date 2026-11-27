from fastapi import Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import SplitterError
from app.models.group import GroupMember
from app.models.settlement import Settlement
from app.schemas.settlement import SettlementCreate
from app.services.idempotency import fingerprint, replay_or_conflict


def _require_group_member(db: Session, group_id: int, user_id: int) -> GroupMember:
    member = (
        db.query(GroupMember)
        .filter(GroupMember.group_id == group_id, GroupMember.user_id == user_id)
        .first()
    )
    if not member:
        raise SplitterError(
            code="NOT_GROUP_MEMBER",
            message="Not a member",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return member


def _get_idempotent_settlement(
    db: Session, group_id: int, from_user: int, idempotency_key: str
) -> Settlement | None:
    return (
        db.query(Settlement)
        .filter(
            Settlement.group_id == group_id,
            Settlement.from_user == from_user,
            Settlement.idempotency_key == idempotency_key,
        )
        .first()
    )


def create_group_settlement(
    db: Session,
    group_id: int,
    user_id: int,
    settlement_in: SettlementCreate,
    idempotency_key: str,
    response: Response,
) -> Settlement:
    request_hash = fingerprint(settlement_in.model_dump(mode="json"))
    _require_group_member(db, group_id, user_id)

    to_member = (
        db.query(GroupMember)
        .filter(
            GroupMember.group_id == group_id,
            GroupMember.user_id == settlement_in.to_user,
        )
        .first()
    )
    if not to_member:
        raise SplitterError(
            code="INVALID_SETTLEMENT",
            message="Receiver not a member",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    if user_id == settlement_in.to_user:
        raise SplitterError(
            code="INVALID_SETTLEMENT",
            message="Cannot settle with yourself",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    existing = _get_idempotent_settlement(db, group_id, user_id, idempotency_key)
    replay = replay_or_conflict(existing, request_hash, response)
    if replay is not None:
        return replay  # type: ignore[return-value]

    new_settlement = Settlement(
        group_id=group_id,
        from_user=user_id,
        to_user=settlement_in.to_user,
        amount_minor=settlement_in.amount_minor,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
    )

    try:
        db.add(new_settlement)
        db.commit()
        db.refresh(new_settlement)
    except IntegrityError:
        db.rollback()
        existing = _get_idempotent_settlement(db, group_id, user_id, idempotency_key)
        replay = replay_or_conflict(existing, request_hash, response)
        if replay is not None:
            return replay  # type: ignore[return-value]
        raise

    return new_settlement


def list_group_settlements(
    db: Session, group_id: int, user_id: int, skip: int, limit: int
) -> list[Settlement]:
    _require_group_member(db, group_id, user_id)
    return (
        db.query(Settlement)
        .filter(Settlement.group_id == group_id)
        .offset(skip)
        .limit(limit)
        .all()
    )
