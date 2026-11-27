from hypothesis import given
from hypothesis import strategies as st

from app.split_engine.core import split
from app.split_engine.types import SplitType


def _net_balances(
    expenses: list[tuple[int, int, dict[int, int], int]],
    settlements: list[tuple[int, int, int]],
) -> dict[int, int]:
    """Compute net balances from signed expenses (sign=+1 or -1) and settlements."""
    balances: dict[int, int] = {}
    for payer, amount, splits, sign in expenses:
        balances[payer] = balances.get(payer, 0) + sign * amount
        for user_id, share in splits.items():
            balances[user_id] = balances.get(user_id, 0) - sign * share

    for from_user, to_user, amount in settlements:
        balances[from_user] = balances.get(from_user, 0) + amount
        balances[to_user] = balances.get(to_user, 0) - amount

    return balances


@given(
    amount=st.integers(min_value=1, max_value=1_000_000),
    participants=st.lists(
        st.integers(min_value=1, max_value=20), min_size=1, max_size=10, unique=True
    ),
    payer_idx=st.integers(min_value=0, max_value=9),
)
def test_reversal_conservation_property(amount, participants, payer_idx):
    payer = participants[payer_idx % len(participants)]
    splits = split(amount, SplitType.EQUAL, participants)
    balances = _net_balances(
        [
            (payer, amount, splits, 1),
            (payer, amount, splits, -1),
        ],
        [],
    )
    assert all(balance == 0 for balance in balances.values())
    assert sum(balances.values()) == 0


@given(
    amount=st.integers(min_value=1, max_value=1_000_000),
    participants=st.lists(
        st.integers(min_value=1, max_value=20), min_size=2, max_size=10, unique=True
    ),
    settlement_amount=st.integers(min_value=1, max_value=1_000_000),
)
def test_settlement_conservation_property(amount, participants, settlement_amount):
    payer, receiver = participants[0], participants[1]
    splits = split(amount, SplitType.EQUAL, participants)
    before = _net_balances([(payer, amount, splits, 1)], [])
    after = _net_balances(
        [(payer, amount, splits, 1)],
        [(receiver, payer, settlement_amount)],
    )
    assert sum(before.values()) == 0
    assert sum(after.values()) == 0
