from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.split_engine.types import SplitType


class ExpenseCreate(BaseModel):
    payer_id: int
    amount_minor: int = Field(..., gt=0, le=1_000_000_000)
    split_type: SplitType
    description: str = Field(..., min_length=1, max_length=500)
    # spec can be a dict (for exact, percentage, shares) or list (for equal)
    spec: dict[int, int] | list[int]


class ExpenseSplitResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    user_id: int
    share_minor: int


class ExpenseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    group_id: int
    payer_id: int
    amount_minor: int
    kind: str
    split_type: SplitType
    description: str | None = None
    reverses_id: int | None = None
    idempotency_key: str
    created_by: int
    created_at: datetime
    splits: list[ExpenseSplitResponse]
