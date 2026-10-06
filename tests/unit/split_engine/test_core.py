import pytest

from app.split_engine.core import split
from app.split_engine.types import SplitType


def test_exact_split():
    # Valid exact split
    result = split(1000, SplitType.EXACT, {1: 400, 2: 600})
    assert result == {1: 400, 2: 600}


def test_exact_split_sum_mismatch():
    # Invalid: amounts don't sum to total
    with pytest.raises(ValueError, match="Exact amounts must sum to the total"):
        split(1000, SplitType.EXACT, {1: 400, 2: 500})


def test_exact_split_negative():
    with pytest.raises(ValueError, match="Exact amounts cannot be negative"):
        split(1000, SplitType.EXACT, {1: -100, 2: 1100})



from app.split_engine.core import _split_by_weights


def test_split_by_weights_indivisible():
    # 100 split 3 ways equally
    # weights: 1, 1, 1 -> total weight 3
    # bases: 33, 33, 33. leftover = 1.
    # user with highest remainder gets the extra paisa.
    # remainder = 100 * 1 % 3 = 1 % 3 = 1 for all.
    # tie breaker: user_id ascending. user 1 gets it.
    result = _split_by_weights(100, {1: 1, 2: 1, 3: 1})
    assert result == {1: 34, 2: 33, 3: 33}


def test_split_by_weights_zero_weight():
    # 0 weight means they get nothing
    result = _split_by_weights(100, {1: 2, 2: 0})
    assert result == {1: 100, 2: 0}


def test_equal_split():
    result = split(100, SplitType.EQUAL, [1, 2, 3])
    assert result == {1: 34, 2: 33, 3: 33}


def test_equal_split_validation():
    with pytest.raises(ValueError, match="at least 1"):
        split(100, SplitType.EQUAL, [])
    with pytest.raises(ValueError, match="duplicate"):
        split(100, SplitType.EQUAL, [1, 1])


def test_percentage_split():
    # 33.33%, 33.33%, 33.34% -> basis points 3333, 3333, 3334
    result = split(1000, SplitType.PERCENTAGE, {1: 3333, 2: 3333, 3: 3334})
    assert result == {1: 333, 2: 333, 3: 334}


def test_percentage_split_validation():
    with pytest.raises(ValueError, match="sum to 10000"):
        split(1000, SplitType.PERCENTAGE, {1: 5000})


def test_percentage_split_negative():
    with pytest.raises(ValueError, match="Percentage basis points cannot be negative"):
        split(1000, SplitType.PERCENTAGE, {1: -1000, 2: 11000})


def test_shares_split():
    result = split(1000, SplitType.SHARES, {1: 1, 2: 3})
    assert result == {1: 250, 2: 750}


def test_shares_split_validation():
    with pytest.raises(ValueError, match="positive integer"):
        split(1000, SplitType.SHARES, {1: 0})
