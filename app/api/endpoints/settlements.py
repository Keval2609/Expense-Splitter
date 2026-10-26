from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.group import GroupMember
from app.models.settlement import Settlement
from app.models.user import User
from app.schemas.settlement import SettlementCreate, SettlementResponse
from app.services.idempotency import fingerprint, replay_or_conflict

router = APIRouter()


@router.post(
    "/{group_id}/settlements",
    response_model=SettlementResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_settlement(
    group_id: int,
    settlement_in: SettlementCreate,
    response: Response,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    request_hash = fingerprint(settlement_in.model_dump(mode="json"))
    from_member = (
        db.query(GroupMember)
        .filter(
            GroupMember.group_id == group_id, GroupMember.user_id == current_user.id
        )
        .first()
    )
    if not from_member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Not a member"
        )

    to_member = (
        db.query(GroupMember)
        .filter(
            GroupMember.group_id == group_id,
            GroupMember.user_id == settlement_in.to_user,
        )
        .first()
    )
    if not to_member:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Receiver not a member"
        )

    if current_user.id == settlement_in.to_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot settle with yourself",
        )

    existing = (
        db.query(Settlement)
        .filter(
            Settlement.group_id == group_id,
            Settlement.from_user == current_user.id,
            Settlement.idempotency_key == idempotency_key,
        )
        .first()
    )
    replay = replay_or_conflict(existing, request_hash, response)
    if replay is not None:
        return replay

    new_settlement = Settlement(
        group_id=group_id,
        from_user=current_user.id,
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
        existing = (
            db.query(Settlement)
            .filter(
                Settlement.group_id == group_id,
                Settlement.from_user == current_user.id,
                Settlement.idempotency_key == idempotency_key,
            )
            .first()
        )
        replay = replay_or_conflict(existing, request_hash, response)
        if replay is not None:
            return replay
        raise

    return new_settlement


@router.get("/{group_id}/settlements", response_model=list[SettlementResponse])
def get_settlements(
    group_id: int,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    member = (
        db.query(GroupMember)
        .filter(
            GroupMember.group_id == group_id, GroupMember.user_id == current_user.id
        )
        .first()
    )
    if not member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Not a member"
        )

    settlements = (
        db.query(Settlement)
        .filter(Settlement.group_id == group_id)
        .offset(skip)
        .limit(limit)
        .all()
    )
    return settlements
