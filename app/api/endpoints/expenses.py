import hashlib
import json
from fastapi import APIRouter, Depends, HTTPException, status, Header, Response
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.exc import IntegrityError

from app.api.deps import get_db, get_current_user
from app.schemas.expense import ExpenseCreate, ExpenseResponse
from app.models.expense import Expense, ExpenseSplit
from app.models.group import GroupMember
from app.models.user import User
from app.split_engine.core import split

router = APIRouter()

@router.post("/{group_id}/expenses", response_model=ExpenseResponse, status_code=status.HTTP_201_CREATED)
def create_expense(
    group_id: int,
    expense_in: ExpenseCreate,
    response: Response,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Verify creator is a member
    creator_member = db.query(GroupMember).filter(
        GroupMember.group_id == group_id, GroupMember.user_id == current_user.id
    ).first()
    if not creator_member:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not a member of this group")

    # Verify payer is a member
    payer_member = db.query(GroupMember).filter(
        GroupMember.group_id == group_id, GroupMember.user_id == expense_in.payer_id
    ).first()
    if not payer_member:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Payer is not a member of the group")

    # Calculate splits
    try:
        split_amounts = split(expense_in.amount_minor, expense_in.split_type, expense_in.spec)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    # Verify all participants are members
    participant_ids = list(split_amounts.keys())
    members = db.query(GroupMember).filter(
        GroupMember.group_id == group_id,
        GroupMember.user_id.in_(participant_ids)
    ).all()
    if len(members) != len(participant_ids):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="One or more participants are not members of the group")

    # Make request hash to satisfy not-null DB constraint
    request_hash = hashlib.sha256(json.dumps(expense_in.model_dump(), sort_keys=True).encode()).hexdigest()

    new_expense = Expense(
        group_id=group_id,
        payer_id=expense_in.payer_id,
        amount_minor=expense_in.amount_minor,
        kind='expense',
        split_type=expense_in.split_type,
        description=expense_in.description,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        created_by=current_user.id
    )

    try:
        with db.begin_nested():
            db.add(new_expense)
            db.flush()
    except IntegrityError:
        # Idempotency key collision
        existing = db.query(Expense).options(joinedload(Expense.splits)).filter(
            Expense.group_id == group_id,
            Expense.idempotency_key == idempotency_key
        ).first()
        if existing:
            response.status_code = status.HTTP_200_OK
            return existing
        raise

    for user_id, share in split_amounts.items():
        if share > 0: # Optimization: skip 0 share records
            db.add(ExpenseSplit(
                expense_id=new_expense.id,
                user_id=user_id,
                share_minor=share
            ))
            
    db.commit()
    db.refresh(new_expense)
    
    # Eager load splits for response
    new_expense = db.query(Expense).options(joinedload(Expense.splits)).filter(Expense.id == new_expense.id).first()
    
    return new_expense
