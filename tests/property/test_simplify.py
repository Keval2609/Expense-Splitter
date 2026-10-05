from collections import defaultdict

from hypothesis import given
from hypothesis import strategies as st

from app.simplify.greedy import simplify_debts_greedy


@st.composite
def zero_sum_balances(draw):
    n = draw(st.integers(min_value=2, max_value=50))
    # generate random values for n-1 people
    balances = {}
    total = 0
    for i in range(1, n):
        b = draw(st.integers(min_value=-1000000, max_value=1000000))
        balances[i] = b
        total += b

    # last person offsets the total
    balances[n] = -total
    return balances


@given(zero_sum_balances())
def test_greedy_solver_properties(balances):
    # Copy original balances for validation
    original_balances = balances.copy()

    # Count how many people have a non-zero balance
    non_zero_users = sum(1 for b in balances.values() if b != 0)

    transfers = simplify_debts_greedy(balances)

    # Property 1 (I10): Transfer count <= n - 1
    if non_zero_users > 0:
        assert len(transfers) <= non_zero_users - 1
    else:
        assert len(transfers) == 0

    # Property 2 (I9): Applying the transfers zeroes every balance
    resolved_balances = defaultdict(int, original_balances)

    for t in transfers:
        # Debtors pay creditors
        resolved_balances[t.from_user] += t.amount_minor
        resolved_balances[t.to_user] -= t.amount_minor

    for user_id, final_balance in resolved_balances.items():
        assert final_balance == 0, (
            f"User {user_id} did not end up with a 0 balance, got {final_balance}"
        )
