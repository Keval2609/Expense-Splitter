from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.group import GroupMember
from app.models.user import User
from app.schemas.balance import BalanceResponse
from app.services.balance import compute_group_balances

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
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Not a member"
        )

    balance_map = compute_group_balances(db, group_id)
    return [BalanceResponse(user_id=u, net_balance=b) for u, b in balance_map.items()]
