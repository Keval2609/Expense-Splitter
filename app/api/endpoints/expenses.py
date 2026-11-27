import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user, get_db
from app.models.expense import Expense, ExpenseSplit
from app.models.group import GroupMember
from app.models.user import User
from app.schemas.expense import ExpenseCreate, ExpenseResponse
from app.services.idempotency import fingerprint, replay_or_conflict
from app.split_engine.core import split

router = APIRouter()


def validate_expense_membership_and_splits(
    db: Session, group_id: int, expense_in: ExpenseCreate
) -> dict[int, int]:
    payer_is_member = (
        db.query(GroupMember)
        .filter(
            GroupMember.group_id == group_id,
            GroupMember.user_id == expense_in.payer_id,
        )
        .first()
    )
    if payer_is_member is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payer is not a member of the group",
        )

    try:
        split_amounts = split(
            expense_in.amount_minor, expense_in.split_type, expense_in.spec
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    participant_ids = list(split_amounts)
    participant_count = (
        db.query(GroupMember)
        .filter(
            GroupMember.group_id == group_id,
            GroupMember.user_id.in_(participant_ids),
        )
        .count()
    )
    if participant_count != len(participant_ids):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="One or more participants are not members of the group",
        )
    return split_amounts


def add_splits(db: Session, expense_id: int, split_amounts: dict[int, int]) -> None:
    for user_id, share in split_amounts.items():
        if share > 0:
            db.add(ExpenseSplit(expense_id=expense_id, user_id=user_id, share_minor=share))


def add_reversal(db: Session, original: Expense, created_by: int) -> Expense:
    reversal = Expense(
        group_id=original.group_id,
        payer_id=original.payer_id,
        amount_minor=original.amount_minor,
        kind="reversal",
        split_type=original.split_type,
        description=f"Reversal of {original.description}",
        reverses_id=original.id,
        idempotency_key=f"reversal_{original.idempotency_key}_{uuid.uuid4()}",
        idempotency_scope="internal_reversal",
        request_hash=fingerprint({"reverses_id": original.id}),
        created_by=created_by,
    )
    db.add(reversal)
    db.flush()
    add_splits(
        db,
        reversal.id,
        {split_record.user_id: split_record.share_minor for split_record in original.splits},
    )
    return reversal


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

    split_amounts = validate_expense_membership_and_splits(db, group_id, expense_in)
    request_hash = fingerprint(expense_in.model_dump(mode="json"))

    existing = (
        db.query(Expense)
        .options(joinedload(Expense.splits))
        .filter(
            Expense.group_id == group_id,
            Expense.idempotency_scope == "create_expense",
            Expense.idempotency_key == idempotency_key,
        )
        .first()
    )

    replay = replay_or_conflict(existing, request_hash, response)
    if replay is not None:
        return replay

    new_expense = Expense(
        group_id=group_id,
        payer_id=expense_in.payer_id,
        amount_minor=expense_in.amount_minor,
        kind="expense",
        split_type=expense_in.split_type,
        description=expense_in.description,
        idempotency_key=idempotency_key,
        idempotency_scope="create_expense",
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
                Expense.group_id == group_id,
                Expense.idempotency_scope == "create_expense",
                Expense.idempotency_key == idempotency_key,
            )
            .first()
        )
        replay = replay_or_conflict(existing, request_hash, response)
        if replay is not None:
            return replay
        raise

    add_splits(db, new_expense.id, split_amounts)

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

    try:
        with db.begin_nested():
            reversal = add_reversal(db, original, current_user.id)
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
    response: Response,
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

    scope = f"edit_expense:{expense_id}"
    request_hash = fingerprint(expense_in.model_dump(mode="json"))

    existing_new = (
        db.query(Expense)
        .options(joinedload(Expense.splits))
        .filter(
            Expense.group_id == group_id,
            Expense.idempotency_scope == scope,
            Expense.idempotency_key == idempotency_key,
        )
        .first()
    )
    replay = replay_or_conflict(existing_new, request_hash, response)
    if replay is not None:
        return replay

    already_reversed = (
        db.query(Expense).filter(Expense.reverses_id == expense_id).first()
    )
    if already_reversed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="ALREADY_REVERSED"
        )

    split_amounts = validate_expense_membership_and_splits(db, group_id, expense_in)

    new_expense = Expense(
        group_id=group_id,
        payer_id=expense_in.payer_id,
        amount_minor=expense_in.amount_minor,
        kind="expense",
        split_type=expense_in.split_type,
        description=expense_in.description,
        idempotency_key=idempotency_key,
        idempotency_scope=scope,
        request_hash=request_hash,
        created_by=current_user.id,
    )

    try:
        with db.begin_nested():
            add_reversal(db, original, current_user.id)

            # Add new expense
            db.add(new_expense)
            db.flush()
            add_splits(db, new_expense.id, split_amounts)
    except IntegrityError:
        existing_new = (
            db.query(Expense)
            .options(joinedload(Expense.splits))
            .filter(
                Expense.group_id == group_id,
                Expense.idempotency_scope == scope,
                Expense.idempotency_key == idempotency_key,
            )
            .first()
        )
        replay = replay_or_conflict(existing_new, request_hash, response)
        if replay is not None:
            return replay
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
