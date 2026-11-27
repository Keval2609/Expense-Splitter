import uuid

from fastapi import Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.errors import SplitterError
from app.models.expense import Expense, ExpenseSplit
from app.models.group import GroupMember
from app.schemas.expense import ExpenseCreate
from app.services.idempotency import fingerprint, replay_or_conflict
from app.split_engine.core import split


def _require_group_member(db: Session, group_id: int, user_id: int) -> GroupMember:
    member = (
        db.query(GroupMember)
        .filter(GroupMember.group_id == group_id, GroupMember.user_id == user_id)
        .first()
    )
    if not member:
        raise SplitterError(
            code="NOT_GROUP_MEMBER",
            message="Not a member of this group",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return member


def validate_expense_membership_and_splits(
    db: Session, group_id: int, expense_in: ExpenseCreate
) -> dict[int, int]:
    """Validate payer membership, compute splits, and verify all participants are members."""
    payer_is_member = (
        db.query(GroupMember)
        .filter(
            GroupMember.group_id == group_id,
            GroupMember.user_id == expense_in.payer_id,
        )
        .first()
    )
    if payer_is_member is None:
        raise SplitterError(
            code="INVALID_SPLIT",
            message="Payer is not a member of the group",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    try:
        split_amounts = split(
            expense_in.amount_minor, expense_in.split_type, expense_in.spec
        )
    except (ValueError, TypeError) as exc:
        raise SplitterError(
            code="INVALID_SPLIT",
            message=str(exc),
            status_code=status.HTTP_400_BAD_REQUEST,
        )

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
        raise SplitterError(
            code="INVALID_SPLIT",
            message="One or more participants are not members of the group",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    return split_amounts


def add_splits(db: Session, expense_id: int, split_amounts: dict[int, int]) -> None:
    for user_id, share in split_amounts.items():
        if share > 0:
            db.add(
                ExpenseSplit(expense_id=expense_id, user_id=user_id, share_minor=share)
            )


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
        {
            split_record.user_id: split_record.share_minor
            for split_record in original.splits
        },
    )
    return reversal


def _get_idempotent_expense(
    db: Session, group_id: int, scope: str, idempotency_key: str
) -> Expense | None:
    return (
        db.query(Expense)
        .options(joinedload(Expense.splits))
        .filter(
            Expense.group_id == group_id,
            Expense.idempotency_scope == scope,
            Expense.idempotency_key == idempotency_key,
        )
        .first()
    )


def _reload_expense_with_splits(db: Session, expense_id: int) -> Expense:
    return (
        db.query(Expense)
        .options(joinedload(Expense.splits))
        .filter(Expense.id == expense_id)
        .first()
    )


def list_group_expenses(
    db: Session, group_id: int, user_id: int, limit: int, offset: int
) -> list[Expense]:
    _require_group_member(db, group_id, user_id)
    return (
        db.query(Expense)
        .options(joinedload(Expense.splits))
        .filter_by(group_id=group_id)
        .order_by(Expense.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


def create_group_expense(
    db: Session,
    group_id: int,
    user_id: int,
    expense_in: ExpenseCreate,
    idempotency_key: str,
    response: Response,
) -> Expense:
    _require_group_member(db, group_id, user_id)
    split_amounts = validate_expense_membership_and_splits(db, group_id, expense_in)
    request_hash = fingerprint(expense_in.model_dump(mode="json"))

    existing = _get_idempotent_expense(db, group_id, "create_expense", idempotency_key)
    replay = replay_or_conflict(existing, request_hash, response)
    if replay is not None:
        return replay  # type: ignore[return-value]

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
        created_by=user_id,
    )

    try:
        with db.begin_nested():
            db.add(new_expense)
            db.flush()
    except IntegrityError:
        existing = _get_idempotent_expense(
            db, group_id, "create_expense", idempotency_key
        )
        replay = replay_or_conflict(existing, request_hash, response)
        if replay is not None:
            return replay  # type: ignore[return-value]
        raise

    add_splits(db, new_expense.id, split_amounts)
    db.commit()
    db.refresh(new_expense)
    return _reload_expense_with_splits(db, new_expense.id)


def reverse_group_expense(
    db: Session, group_id: int, expense_id: int, user_id: int
) -> Expense:
    _require_group_member(db, group_id, user_id)
    original = (
        db.query(Expense)
        .options(joinedload(Expense.splits))
        .filter(Expense.id == expense_id, Expense.group_id == group_id)
        .first()
    )
    if not original:
        raise SplitterError(
            code="EXPENSE_NOT_FOUND",
            message="Expense not found",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if original.kind == "reversal":
        raise SplitterError(
            code="INVALID_SPLIT",
            message="Cannot reverse a reversal",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if db.query(Expense).filter(Expense.reverses_id == expense_id).first():
        raise SplitterError(
            code="EXPENSE_ALREADY_REVERSED",
            message="ALREADY_REVERSED",
            status_code=status.HTTP_409_CONFLICT,
        )

    try:
        with db.begin_nested():
            reversal = add_reversal(db, original, user_id)
    except IntegrityError:
        raise SplitterError(
            code="EXPENSE_ALREADY_REVERSED",
            message="ALREADY_REVERSED",
            status_code=status.HTTP_409_CONFLICT,
        )

    db.commit()
    db.refresh(reversal)
    return _reload_expense_with_splits(db, reversal.id)


def edit_group_expense(
    db: Session,
    group_id: int,
    expense_id: int,
    user_id: int,
    expense_in: ExpenseCreate,
    idempotency_key: str,
    response: Response,
) -> Expense:
    _require_group_member(db, group_id, user_id)
    original = (
        db.query(Expense)
        .options(joinedload(Expense.splits))
        .filter(Expense.id == expense_id, Expense.group_id == group_id)
        .first()
    )
    if not original:
        raise SplitterError(
            code="EXPENSE_NOT_FOUND",
            message="Expense not found",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if original.kind == "reversal":
        raise SplitterError(
            code="INVALID_SPLIT",
            message="Cannot edit a reversal",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    scope = f"edit_expense:{expense_id}"
    request_hash = fingerprint(expense_in.model_dump(mode="json"))

    existing_new = _get_idempotent_expense(db, group_id, scope, idempotency_key)
    replay = replay_or_conflict(existing_new, request_hash, response)
    if replay is not None:
        return replay  # type: ignore[return-value]

    if db.query(Expense).filter(Expense.reverses_id == expense_id).first():
        raise SplitterError(
            code="EXPENSE_ALREADY_REVERSED",
            message="ALREADY_REVERSED",
            status_code=status.HTTP_409_CONFLICT,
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
        created_by=user_id,
    )

    try:
        with db.begin_nested():
            add_reversal(db, original, user_id)
            db.add(new_expense)
            db.flush()
            add_splits(db, new_expense.id, split_amounts)
    except IntegrityError:
        existing_new = _get_idempotent_expense(db, group_id, scope, idempotency_key)
        replay = replay_or_conflict(existing_new, request_hash, response)
        if replay is not None:
            return replay  # type: ignore[return-value]
        raise SplitterError(
            code="EXPENSE_ALREADY_REVERSED",
            message="ALREADY_REVERSED or Conflict",
            status_code=status.HTTP_409_CONFLICT,
        )

    db.commit()
    db.refresh(new_expense)
    return _reload_expense_with_splits(db, new_expense.id)
