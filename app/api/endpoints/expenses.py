import hashlib
import json
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user, get_db
from app.models.expense import Expense, ExpenseSplit
from app.models.group import GroupMember
from app.models.user import User
from app.schemas.expense import ExpenseCreate, ExpenseResponse
from app.split_engine.core import split

router = APIRouter()


@router.get("/{group_id}/expenses", response_model=list[ExpenseResponse])
def list_expenses(
    group_id: int,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    member = (
        db.query(GroupMember)
        .filter_by(group_id=group_id, user_id=current_user.id)
        .first()
    )
    if not member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Not a member"
        )

    expenses = (
        db.query(Expense)
        .options(joinedload(Expense.splits))
        .filter_by(group_id=group_id)
        .order_by(Expense.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    return expenses


@router.post(
    "/{group_id}/expenses",
    response_model=ExpenseResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_expense(
    group_id: int,
    expense_in: ExpenseCreate,
    response: Response,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Verify creator is a member
    creator_member = (
        db.query(GroupMember)
        .filter(
            GroupMember.group_id == group_id, GroupMember.user_id == current_user.id
        )
        .first()
    )
    if not creator_member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Not a member of this group"
        )

    # Verify payer is a member
    payer_member = (
        db.query(GroupMember)
        .filter(
            GroupMember.group_id == group_id, GroupMember.user_id == expense_in.payer_id
        )
        .first()
    )
    if not payer_member:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payer is not a member of the group",
        )

    # Calculate splits
    try:
        split_amounts = split(
            expense_in.amount_minor, expense_in.split_type, expense_in.spec
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    # Verify all participants are members
    participant_ids = list(split_amounts.keys())
    members = (
        db.query(GroupMember)
        .filter(
            GroupMember.group_id == group_id, GroupMember.user_id.in_(participant_ids)
        )
        .all()
    )
    if len(members) != len(participant_ids):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="One or more participants are not members of the group",
        )

    # Make request hash to satisfy not-null DB constraint
    request_hash = hashlib.sha256(
        json.dumps(expense_in.model_dump(), sort_keys=True).encode()
    ).hexdigest()

    existing = (
        db.query(Expense)
        .options(joinedload(Expense.splits))
        .filter(
            Expense.group_id == group_id, Expense.idempotency_key == idempotency_key
        )
        .first()
    )

    if existing:
        if existing.request_hash != request_hash:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="IDEMPOTENCY_KEY_REUSED",
            )
        response.status_code = status.HTTP_200_OK
        return existing

    new_expense = Expense(
        group_id=group_id,
        payer_id=expense_in.payer_id,
        amount_minor=expense_in.amount_minor,
        kind="expense",
        split_type=expense_in.split_type,
        description=expense_in.description,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        created_by=current_user.id,
    )

    try:
        with db.begin_nested():
            db.add(new_expense)
            db.flush()
    except IntegrityError:
        # Idempotency key collision
        existing = (
            db.query(Expense)
            .options(joinedload(Expense.splits))
            .filter(
                Expense.group_id == group_id, Expense.idempotency_key == idempotency_key
            )
            .first()
        )
        if existing is None:
            raise
        if existing.request_hash != request_hash:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="IDEMPOTENCY_KEY_REUSED",
            )
        response.status_code = status.HTTP_200_OK
        return existing

    for user_id, share in split_amounts.items():
        if share > 0:  # Optimization: skip 0 share records
            db.add(
                ExpenseSplit(
                    expense_id=new_expense.id, user_id=user_id, share_minor=share
                )
            )

    db.commit()
    db.refresh(new_expense)

    # Eager load splits for response
    new_expense = (
        db.query(Expense)
        .options(joinedload(Expense.splits))
        .filter(Expense.id == new_expense.id)
        .first()
    )

    return new_expense


@router.delete("/{group_id}/expenses/{expense_id}", response_model=ExpenseResponse)
def delete_expense(
    group_id: int,
    expense_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    member = (
        db.query(GroupMember)
        .filter_by(group_id=group_id, user_id=current_user.id)
        .first()
    )
    if not member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Not a member of this group"
        )

    original = (
        db.query(Expense)
        .options(joinedload(Expense.splits))
        .filter(Expense.id == expense_id, Expense.group_id == group_id)
        .first()
    )
    if not original:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found"
        )

    if original.kind == "reversal":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot reverse a reversal"
        )

    already_reversed = (
        db.query(Expense).filter(Expense.reverses_id == expense_id).first()
    )
    if already_reversed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="ALREADY_REVERSED"
        )

    request_hash_payload = f"reversal_{original.id}_{uuid.uuid4()}"
    request_hash = hashlib.sha256(request_hash_payload.encode()).hexdigest()

    reversal = Expense(
        group_id=group_id,
        payer_id=original.payer_id,
        amount_minor=original.amount_minor,
        kind="reversal",
        split_type=original.split_type,
        description=f"Reversal of {original.description}",
        reverses_id=original.id,
        idempotency_key=f"reversal_{original.idempotency_key}_{uuid.uuid4()}",
        request_hash=request_hash,
        created_by=current_user.id,
    )

    try:
        with db.begin_nested():
            db.add(reversal)
            db.flush()

            for split_record in original.splits:
                db.add(
                    ExpenseSplit(
                        expense_id=reversal.id,
                        user_id=split_record.user_id,
                        share_minor=split_record.share_minor,
                    )
                )
    except IntegrityError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="ALREADY_REVERSED"
        )

    db.commit()
    db.refresh(reversal)

    reversal = (
        db.query(Expense)
        .options(joinedload(Expense.splits))
        .filter(Expense.id == reversal.id)
        .first()
    )
    return reversal


@router.put("/{group_id}/expenses/{expense_id}", response_model=ExpenseResponse)
def edit_expense(
    group_id: int,
    expense_id: int,
    expense_in: ExpenseCreate,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    member = (
        db.query(GroupMember)
        .filter_by(group_id=group_id, user_id=current_user.id)
        .first()
    )
    if not member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Not a member of this group"
        )

    original = (
        db.query(Expense)
        .options(joinedload(Expense.splits))
        .filter(Expense.id == expense_id, Expense.group_id == group_id)
        .first()
    )
    if not original:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found"
        )

    if original.kind == "reversal":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot edit a reversal"
        )

    request_hash = hashlib.sha256(
        json.dumps(expense_in.model_dump(), sort_keys=True).encode()
    ).hexdigest()

    existing_new = (
        db.query(Expense)
        .options(joinedload(Expense.splits))
        .filter(
            Expense.group_id == group_id, Expense.idempotency_key == idempotency_key
        )
        .first()
    )
    if existing_new:
        if existing_new.request_hash != request_hash:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="IDEMPOTENCY_KEY_REUSED"
            )
        return existing_new

    already_reversed = (
        db.query(Expense).filter(Expense.reverses_id == expense_id).first()
    )
    if already_reversed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="ALREADY_REVERSED"
        )

    # Verify payer is a member
    payer_member = (
        db.query(GroupMember)
        .filter(
            GroupMember.group_id == group_id, GroupMember.user_id == expense_in.payer_id
        )
        .first()
    )
    if not payer_member:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payer is not a member of the group",
        )

    # Calculate splits
    try:
        split_amounts = split(
            expense_in.amount_minor, expense_in.split_type, expense_in.spec
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    # Verify all participants are members
    participant_ids = list(split_amounts.keys())
    members = (
        db.query(GroupMember)
        .filter(
            GroupMember.group_id == group_id, GroupMember.user_id.in_(participant_ids)
        )
        .all()
    )
    if len(members) != len(participant_ids):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="One or more participants are not members of the group",
        )

    request_hash = hashlib.sha256(
        json.dumps(expense_in.model_dump(), sort_keys=True).encode()
    ).hexdigest()

    reversal_hash_payload = f"reversal_{original.id}_{uuid.uuid4()}"
    reversal_hash = hashlib.sha256(reversal_hash_payload.encode()).hexdigest()

    reversal = Expense(
        group_id=group_id,
        payer_id=original.payer_id,
        amount_minor=original.amount_minor,
        kind="reversal",
        split_type=original.split_type,
        description=f"Reversal of {original.description}",
        reverses_id=original.id,
        idempotency_key=f"reversal_{original.idempotency_key}_{uuid.uuid4()}",
        request_hash=reversal_hash,
        created_by=current_user.id,
    )

    new_expense = Expense(
        group_id=group_id,
        payer_id=expense_in.payer_id,
        amount_minor=expense_in.amount_minor,
        kind="expense",
        split_type=expense_in.split_type,
        description=expense_in.description,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        created_by=current_user.id,
    )

    try:
        with db.begin_nested():
            # Add reversal
            db.add(reversal)
            db.flush()
            for split_record in original.splits:
                db.add(
                    ExpenseSplit(
                        expense_id=reversal.id,
                        user_id=split_record.user_id,
                        share_minor=split_record.share_minor,
                    )
                )

            # Add new expense
            db.add(new_expense)
            db.flush()
            for user_id, share in split_amounts.items():
                if share > 0:
                    db.add(
                        ExpenseSplit(
                            expense_id=new_expense.id,
                            user_id=user_id,
                            share_minor=share,
                        )
                    )
    except IntegrityError:
        existing_new = (
            db.query(Expense)
            .options(joinedload(Expense.splits))
            .filter(
                Expense.group_id == group_id, Expense.idempotency_key == idempotency_key
            )
            .first()
        )
        if existing_new:
            if existing_new.request_hash != request_hash:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT, detail="IDEMPOTENCY_KEY_REUSED"
                )
            return existing_new
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="ALREADY_REVERSED or Conflict"
        )

    db.commit()
    db.refresh(new_expense)

    new_expense = (
        db.query(Expense)
        .options(joinedload(Expense.splits))
        .filter(Expense.id == new_expense.id)
        .first()
    )
    return new_expense
