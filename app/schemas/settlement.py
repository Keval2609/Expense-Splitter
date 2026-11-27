from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class SettlementCreate(BaseModel):
    to_user: int
    amount_minor: int = Field(gt=0, le=1_000_000_000)


class SettlementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    group_id: int
    from_user: int
    to_user: int
    amount_minor: int
    idempotency_key: str
    created_at: datetime
