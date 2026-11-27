from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.errors import SplitterError
from app.models.group import GroupMember
from app.models.user import User
from app.schemas.simplify import SimplifyResponse
from app.services.balance import compute_group_balances
from app.simplify.exact import simplify_debts_exact
from app.simplify.greedy import simplify_debts_greedy

router = APIRouter()


@router.get("/{group_id}/simplify", response_model=SimplifyResponse)
def get_simplification(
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
    non_zero_count = sum(1 for b in balance_map.values() if b != 0)

    if non_zero_count <= 16:
        transfers = simplify_debts_exact(balance_map)
        method = "exact"
        optimal = True
    else:
        transfers = simplify_debts_greedy(balance_map)
        method = "greedy"
        optimal = False

    return SimplifyResponse(method=method, optimal=optimal, transfers=transfers)
