from pydantic import BaseModel


class BalanceResponse(BaseModel):
    user_id: int
    net_balance: int
