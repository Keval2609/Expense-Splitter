from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.group import GroupMember
from app.models.settlement import Settlement
from app.models.user import User
from app.schemas.settlement import SettlementCreate, SettlementResponse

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

    new_settlement = Settlement(
        group_id=group_id,
        from_user=current_user.id,
        to_user=settlement_in.to_user,
        amount_minor=settlement_in.amount_minor,
        idempotency_key=idempotency_key,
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
                Settlement.idempotency_key == idempotency_key,
            )
            .first()
        )
        if existing:
            response.status_code = status.HTTP_200_OK
            return existing
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Integrity error"
        )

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
