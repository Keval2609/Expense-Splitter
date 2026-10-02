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
