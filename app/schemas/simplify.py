from pydantic import BaseModel
from typing import List

class Transfer(BaseModel):
    from_user: int
    to_user: int
    amount_minor: int

class SimplifyResponse(BaseModel):
    method: str
    transfers: List[Transfer]
