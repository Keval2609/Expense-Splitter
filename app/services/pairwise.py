from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, TypedDict


@dataclass(frozen=True)
class PairwiseExpense:
    payer_id: int
    kind: Literal["expense", "reversal"]
    shares: Mapping[int, int]


@dataclass(frozen=True)
class PairwiseSettlement:
    from_user: int
    to_user: int
    amount_minor: int


class PairwiseBalance(TypedDict):
    user_id: int
    other_user_id: int
    net_amount_minor: int


def calculate_pairwise_balances(
    member_ids: Sequence[int],
    expenses: Iterable[PairwiseExpense],
    settlements: Iterable[PairwiseSettlement],
    user_id: int | None = None,
) -> list[PairwiseBalance]:
    """Positive amounts mean the other user owes the target user."""
    pair_debts: dict[tuple[int, int], int] = defaultdict(int)
    for expense in expenses:
        sign = 1 if expense.kind == "expense" else -1
        for participant_id, share_minor in expense.shares.items():
            if participant_id == expense.payer_id:
                continue
            signed_share = share_minor * sign
            pair_debts[(expense.payer_id, participant_id)] += signed_share
            pair_debts[(participant_id, expense.payer_id)] -= signed_share

    for settlement in settlements:
        pair_debts[(settlement.from_user, settlement.to_user)] += (
            settlement.amount_minor
        )
        pair_debts[(settlement.to_user, settlement.from_user)] -= (
            settlement.amount_minor
        )

    balances: list[PairwiseBalance] = []
    target_users = [user_id] if user_id is not None else member_ids
    for target_user_id in target_users:
        for other_user_id in member_ids:
            if target_user_id == other_user_id:
                continue
            balances.append(
                {
                    "user_id": target_user_id,
                    "other_user_id": other_user_id,
                    "net_amount_minor": pair_debts[(target_user_id, other_user_id)],
                }
            )
    return balances
