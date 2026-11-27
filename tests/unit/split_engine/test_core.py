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
    with pytest.raises(ValueError, match="non-empty list"):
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



def test_total_validation():
    with pytest.raises(ValueError, match="cannot be negative"):
        split(-1, SplitType.EQUAL, [1, 2])
    with pytest.raises(TypeError, match="must be an integer"):
        split(True, SplitType.EQUAL, [1, 2])
    with pytest.raises(TypeError, match="must be an integer"):
        split(10.5, SplitType.EQUAL, [1, 2])  # type: ignore[arg-type]


def test_split_type_validation():
    with pytest.raises(TypeError, match="must be a SplitType"):
        split(100, "equal", [1, 2])  # type: ignore[arg-type]


def test_spec_strict_int_validation():
    with pytest.raises(TypeError, match="Split values must be integers"):
        split(100, SplitType.EXACT, {1: 50.0, 2: 50})  # type: ignore[dict-item]
    with pytest.raises(TypeError, match="Split values must be integers"):
        split(100, SplitType.SHARES, {1: True, 2: 1})
    with pytest.raises(TypeError, match="Participant IDs must be integers"):
        split(100, SplitType.EQUAL, [1.0, 2])  # type: ignore[list-item]
    with pytest.raises(TypeError, match="Participant IDs must be integers"):
        split(100, SplitType.EQUAL, [True, 2])
    with pytest.raises(TypeError, match="Participant IDs must be integers"):
        split(100, SplitType.PERCENTAGE, {1.0: 10000})  # type: ignore[dict-item]


@pytest.mark.parametrize(
    "split_type, spec",
    [
        (SplitType.EQUAL, []),
        (SplitType.EXACT, {}),
        (SplitType.PERCENTAGE, {}),
        (SplitType.SHARES, {}),
    ],
)
def test_empty_spec_rejected(split_type, spec):
    with pytest.raises(ValueError, match="non-empty"):
        split(100, split_type, spec)


def test_exact_split_no_aliasing():
    spec = {1: 40, 2: 60}
    result = split(100, SplitType.EXACT, spec)
    result[1] = 999
    assert spec == {1: 40, 2: 60}


def test_split_by_weights_non_positive_total_weight():
    with pytest.raises(ValueError, match="Total weight must be positive"):
        _split_by_weights(0, {1: 0})
