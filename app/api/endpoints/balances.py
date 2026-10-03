from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import case, func, union_all
from app.api.deps import get_db, get_current_user
from app.models.user import User
from app.models.group import GroupMember
from app.models.expense import Expense, ExpenseSplit
from app.models.settlement import Settlement
from app.schemas.balance import BalanceResponse

router = APIRouter()

@router.get("/{group_id}/balances", response_model=List[BalanceResponse])
def get_balances(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    member = db.query(GroupMember).filter(GroupMember.group_id == group_id, GroupMember.user_id == current_user.id).first()
    if not member:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not a member")
        
    paid_q = db.query(
        Expense.payer_id.label("user_id"),
        case((Expense.kind == "expense", Expense.amount_minor), else_=-Expense.amount_minor).label("amount")
    ).filter(Expense.group_id == group_id)

    owed_q = db.query(
        ExpenseSplit.user_id,
        case((Expense.kind == "expense", -ExpenseSplit.share_minor), else_=ExpenseSplit.share_minor).label("amount")
    ).join(Expense).filter(Expense.group_id == group_id)

    settled_out_q = db.query(
        Settlement.from_user.label("user_id"),
        Settlement.amount_minor.label("amount")
    ).filter(Settlement.group_id == group_id)

    settled_in_q = db.query(
        Settlement.to_user.label("user_id"),
        (-Settlement.amount_minor).label("amount")
    ).filter(Settlement.group_id == group_id)

    ledger = union_all(paid_q, owed_q, settled_out_q, settled_in_q).alias("ledger")

    balances = db.query(
        ledger.c.user_id,
        func.sum(ledger.c.amount).label("net_balance")
    ).group_by(ledger.c.user_id).all()
    
    # Optional: Fill 0 for members with no activity
    all_members = db.query(GroupMember.user_id).filter(GroupMember.group_id == group_id).all()
    balance_map = {row.user_id: int(row.net_balance or 0) for row in balances}
    
    return [BalanceResponse(user_id=m.user_id, net_balance=balance_map.get(m.user_id, 0)) for m in all_members]
