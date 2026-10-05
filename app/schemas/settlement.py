from datetime import datetime

from pydantic import BaseModel, ConfigDict


class SettlementCreate(BaseModel):
    to_user: int
    amount_minor: int


class SettlementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    group_id: int
    from_user: int
    to_user: int
    amount_minor: int
    idempotency_key: str
    created_at: datetime
