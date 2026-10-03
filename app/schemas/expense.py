from pydantic import BaseModel, ConfigDict
from typing import Dict, List, Union, Optional
from datetime import datetime
from app.split_engine.types import SplitType

class ExpenseCreate(BaseModel):
    payer_id: int
    amount_minor: int
    split_type: SplitType
    description: str
    # spec can be a dict (for exact, percentage, shares) or list (for equal)
    spec: Union[Dict[int, int], List[int]]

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
    description: Optional[str] = None
    reverses_id: Optional[int] = None
    idempotency_key: str
    created_by: int
    created_at: datetime
    splits: List[ExpenseSplitResponse]
