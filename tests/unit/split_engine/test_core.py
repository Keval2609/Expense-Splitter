import pytest
from app.split_engine.types import SplitType
from app.split_engine.core import split

def test_exact_split():
    # Valid exact split
    result = split(1000, SplitType.EXACT, {1: 400, 2: 600})
    assert result == {1: 400, 2: 600}

def test_exact_split_sum_mismatch():
    # Invalid: amounts don't sum to total
    with pytest.raises(ValueError, match="Exact amounts must sum to the total"):
        split(1000, SplitType.EXACT, {1: 400, 2: 500})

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
