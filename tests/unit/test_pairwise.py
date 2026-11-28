import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.services import pairwise


def test_pairwise_reversal_cancels_expense_and_skips_self_splits():
    expenses = [
        pairwise.PairwiseExpense(1, "expense", {1: 40, 2: 60}),
        pairwise.PairwiseExpense(1, "reversal", {1: 40, 2: 60}),
    ]
    assert pairwise.calculate_pairwise_balances([1, 2], expenses, []) == [
        {"user_id": 1, "other_user_id": 2, "net_amount_minor": 0},
        {"user_id": 2, "other_user_id": 1, "net_amount_minor": 0},
    ]


def test_pairwise_settlement_reduces_debt_and_preserves_order():
    expenses = [pairwise.PairwiseExpense(1, "expense", {1: 40, 2: 60})]
    settlements = [pairwise.PairwiseSettlement(2, 1, 25)]
    assert pairwise.calculate_pairwise_balances([2, 1, 3], expenses, settlements) == [
        {"user_id": 2, "other_user_id": 1, "net_amount_minor": -35},
        {"user_id": 2, "other_user_id": 3, "net_amount_minor": 0},
        {"user_id": 1, "other_user_id": 2, "net_amount_minor": 35},
        {"user_id": 1, "other_user_id": 3, "net_amount_minor": 0},
        {"user_id": 3, "other_user_id": 2, "net_amount_minor": 0},
        {"user_id": 3, "other_user_id": 1, "net_amount_minor": 0},
    ]


@pytest.mark.parametrize("user_id", [1, 2, 99])
def test_pairwise_user_filter_matches_full_rows(user_id):
    expenses = [pairwise.PairwiseExpense(1, "expense", {2: 60})]
    full = pairwise.calculate_pairwise_balances([1, 2], expenses, [])
    filtered = pairwise.calculate_pairwise_balances([1, 2], expenses, [], user_id)
    if user_id in (1, 2):
        assert filtered == [row for row in full if row["user_id"] == user_id]
    else:
        assert filtered == [
            {"user_id": 99, "other_user_id": 1, "net_amount_minor": 0},
            {"user_id": 99, "other_user_id": 2, "net_amount_minor": 0},
        ]


def test_pairwise_empty_ledger_and_single_member():
    assert pairwise.calculate_pairwise_balances([], [], []) == []
    assert pairwise.calculate_pairwise_balances([1], [], []) == []


@given(
    shares=st.lists(st.integers(0, 100000), min_size=3, max_size=3),
    settlement_amount=st.integers(0, 100000),
    reversed_expense=st.booleans(),
)
def test_pairwise_antisymmetry_and_net_reconciliation(
    shares, settlement_amount, reversed_expense
):
    member_ids = [1, 2, 3]
    expenses = [pairwise.PairwiseExpense(1, "expense", dict(zip(member_ids, shares)))]
    if reversed_expense:
        expenses.append(
            pairwise.PairwiseExpense(1, "reversal", dict(zip(member_ids, shares)))
        )
    settlements = [pairwise.PairwiseSettlement(2, 1, settlement_amount)]
    rows = pairwise.calculate_pairwise_balances(member_ids, expenses, settlements)
    balances = {member_id: 0 for member_id in member_ids}
    if not reversed_expense:
        balances[1] += sum(shares)
        for member_id, share in zip(member_ids, shares):
            balances[member_id] -= share
    balances[2] += settlement_amount
    balances[1] -= settlement_amount
    pair_debts = {
        (row["user_id"], row["other_user_id"]): row["net_amount_minor"] for row in rows
    }
    for (creditor_id, debtor_id), amount in pair_debts.items():
        assert amount == -pair_debts[(debtor_id, creditor_id)]
    for member_id in member_ids:
        assert (
            sum(row["net_amount_minor"] for row in rows if row["user_id"] == member_id)
            == balances[member_id]
        )
