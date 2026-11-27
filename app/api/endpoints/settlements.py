from fastapi import APIRouter, Depends, Header, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.settlement import SettlementCreate, SettlementResponse
from app.services.settlement_service import (
    create_group_settlement,
    list_group_settlements,
)

router = APIRouter()


@router.post(
    "/{group_id}/settlements",
    response_model=SettlementResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_settlement(
    group_id: int,
    settlement_in: SettlementCreate,
    response: Response,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return create_group_settlement(
        db, group_id, current_user.id, settlement_in, idempotency_key, response
    )


@router.get("/{group_id}/settlements", response_model=list[SettlementResponse])
def get_settlements(
    group_id: int,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return list_group_settlements(db, group_id, current_user.id, skip, limit)
