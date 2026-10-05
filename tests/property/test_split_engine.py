from hypothesis import given
from hypothesis import strategies as st

from app.split_engine.core import _split_by_weights


# Total between 0 and 1,000,000,000 paise (10 million units)
@given(
    total=st.integers(min_value=0, max_value=1_000_000_000),
    weights=st.dictionaries(
        keys=st.integers(min_value=1, max_value=100),
        values=st.integers(min_value=1, max_value=10000),
        min_size=1,
        max_size=50,
    ),
)
def test_shares_always_sum_to_total(total, weights):
    result = _split_by_weights(total, weights)
    assert sum(result.values()) == total


@given(
    total=st.integers(min_value=0, max_value=1_000_000_000),
    weights=st.dictionaries(
        keys=st.integers(min_value=1, max_value=100),
        values=st.integers(min_value=1, max_value=10000),
        min_size=1,
        max_size=50,
    ),
)
def test_no_share_differs_by_more_than_one_paisa(total, weights):
    result = _split_by_weights(total, weights)
    total_weight = sum(weights.values())

    for u, share in result.items():
        w = weights[u]
        # ideal is total * w / total_weight (exact rational number)
        # We want to assert |share - ideal| < 1
        # which means: share * total_weight - total * w is between -total_weight and total_weight
        diff = share * total_weight - total * w
        assert -total_weight <= diff <= total_weight
