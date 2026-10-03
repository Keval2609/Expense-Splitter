from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.api.deps import get_db, get_current_user
from app.models.user import User
from app.models.group import GroupMember
from app.schemas.simplify import SimplifyResponse
from app.services.balance import compute_group_balances
from app.simplify.greedy import simplify_debts_greedy

router = APIRouter()

@router.get("/{group_id}/simplify", response_model=SimplifyResponse)
def get_simplification(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    member = db.query(GroupMember).filter(GroupMember.group_id == group_id, GroupMember.user_id == current_user.id).first()
    if not member:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not a member")
        
    balance_map = compute_group_balances(db, group_id)
    transfers = simplify_debts_greedy(balance_map)
    
    return SimplifyResponse(
        method="greedy",
        transfers=transfers
    )
