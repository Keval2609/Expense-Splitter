from pydantic import BaseModel


class Transfer(BaseModel):
    from_user: int
    to_user: int
    amount_minor: int


class SimplifyResponse(BaseModel):
    method: str
    optimal: bool
    transfers: list[Transfer]
