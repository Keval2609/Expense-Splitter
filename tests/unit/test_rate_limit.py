from concurrent.futures import ThreadPoolExecutor

import pytest

from app.services.rate_limit import (
    LimiterCapacity,
    LimitExceeded,
    Rule,
    SlidingWindowLimiter,
)


def test_rolling_window_and_rejection_does_not_extend_it():
    now = [0.0]
    limiter = SlidingWindowLimiter(10, clock=lambda: now[0])
    rules = [Rule("a", 2, 60)]
    limiter.check(rules)
    now[0] = 10
    limiter.check(rules)
    now[0] = 59.1
    with pytest.raises(LimitExceeded) as error:
        limiter.check(rules)
    assert error.value.retry_after == 1
    now[0] = 60
    limiter.check(rules)
    with pytest.raises(LimitExceeded) as error:
        limiter.check(rules)
    assert error.value.retry_after == 10
    now[0] = 70.1
    limiter.check(rules)


def test_multiple_rules_use_longest_wait_and_reject_atomically():
    limiter = SlidingWindowLimiter(10, clock=lambda: 0)
    limiter.check([Rule("a", 1, 60), Rule("b", 1, 3600)])
    with pytest.raises(LimitExceeded) as error:
        limiter.check([Rule("a", 1, 60), Rule("b", 1, 3600), Rule("c", 1, 60)])
    assert error.value.retry_after == 3600
    limiter.check([Rule("c", 1, 60)])


def test_rejected_pair_does_not_consume_ip_quota():
    limiter = SlidingWindowLimiter(10, clock=lambda: 0)
    limiter.check([Rule("ip", 2, 60), Rule("pair", 1, 60)])
    with pytest.raises(LimitExceeded):
        limiter.check([Rule("ip", 2, 60), Rule("pair", 1, 60)])
    limiter.check([Rule("ip", 2, 60), Rule("other-pair", 1, 60)])


def test_capacity_is_bounded_and_recovers_after_expiry():
    now = [0.0]
    limiter = SlidingWindowLimiter(2, clock=lambda: now[0])
    limiter.check([Rule("a", 2, 60)])
    with pytest.raises(LimiterCapacity):
        limiter.check([Rule("a", 2, 60), Rule("b", 1, 60), Rule("c", 1, 60)])
    limiter.check([Rule("a", 2, 60)])
    limiter.check([Rule("b", 1, 60)])
    for i in range(100):
        with pytest.raises(LimiterCapacity):
            limiter.check([Rule(str(i), 1, 60)])
    assert len(limiter._buckets) == 2
    with pytest.raises(LimitExceeded):
        limiter.check([Rule("a", 2, 60)])
    now[0] = 60
    limiter.check([Rule("c", 1, 60)])
    assert len(limiter._buckets) == 1


def test_concurrent_requests_cannot_exceed_either_rule():
    limiter = SlidingWindowLimiter(10, clock=lambda: 0)

    def attempt(_):
        try:
            limiter.check([Rule("ip", 10, 60), Rule("pair", 5, 60)])
            return True
        except LimitExceeded:
            return False

    with ThreadPoolExecutor(max_workers=20) as executor:
        assert sum(executor.map(attempt, range(100))) == 5


def test_retry_after_rounds_up():
    now = [0.0]
    limiter = SlidingWindowLimiter(1, clock=lambda: now[0])
    limiter.check([Rule("a", 1, 60)])
    now[0] = 10.1
    with pytest.raises(LimitExceeded) as error:
        limiter.check([Rule("a", 1, 60)])
    assert error.value.retry_after == 50
