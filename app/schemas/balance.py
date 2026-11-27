from pydantic import BaseModel


class BalanceResponse(BaseModel):
    user_id: int
    net_balance: int


class PairwiseBalanceResponse(BaseModel):
    user_id: int
    other_user_id: int
    net_amount_minor: (
        int  # positive: other_user owes user; negative: user owes other_user
    )
