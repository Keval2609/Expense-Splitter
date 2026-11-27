from fastapi import APIRouter, Depends, Header, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.expense import ExpenseCreate, ExpenseResponse
from app.services.expense_service import (
    create_group_expense,
    edit_group_expense,
    list_group_expenses,
    reverse_group_expense,
)

router = APIRouter()


@router.get("/{group_id}/expenses", response_model=list[ExpenseResponse])
def list_expenses(
    group_id: int,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return list_group_expenses(db, group_id, current_user.id, limit, offset)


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
    return create_group_expense(
        db, group_id, current_user.id, expense_in, idempotency_key, response
    )


@router.delete("/{group_id}/expenses/{expense_id}", response_model=ExpenseResponse)
def delete_expense(
    group_id: int,
    expense_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return reverse_group_expense(db, group_id, expense_id, current_user.id)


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
    return edit_group_expense(
        db,
        group_id,
        expense_id,
        current_user.id,
        expense_in,
        idempotency_key,
        response,
    )
