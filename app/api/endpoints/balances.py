from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.errors import SplitterError
from app.models.group import GroupMember
from app.models.user import User
from app.schemas.balance import BalanceResponse, PairwiseBalanceResponse
from app.services.balance import compute_group_balances, compute_pairwise_balances

router = APIRouter()


@router.get("/{group_id}/balances", response_model=list[BalanceResponse])
def get_balances(
    group_id: int,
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
        raise SplitterError(
            code="NOT_GROUP_MEMBER",
            message="Not a member",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    balance_map = compute_group_balances(db, group_id)
    return [BalanceResponse(user_id=u, net_balance=b) for u, b in balance_map.items()]


@router.get(
    "/{group_id}/balances/pairwise", response_model=list[PairwiseBalanceResponse]
)
def get_pairwise_balances(
    group_id: int,
    user_id: int | None = None,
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
        raise SplitterError(
            code="NOT_GROUP_MEMBER",
            message="Not a member",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    return compute_pairwise_balances(db, group_id, user_id=user_id)
