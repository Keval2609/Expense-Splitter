from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from math import ceil
from threading import Lock
from time import monotonic


@dataclass(frozen=True)
class Rule:
    key: str
    limit: int
    window_seconds: int


class LimitExceeded(Exception):
    def __init__(self, retry_after: int):
        self.retry_after = retry_after
        super().__init__("Rate limit exceeded")


class LimiterCapacity(Exception):
    pass


@dataclass
class _Bucket:
    window_seconds: int
    timestamps: deque[float]


class SlidingWindowLimiter:
    def __init__(self, max_keys: int, clock: Callable[[], float] = monotonic):
        self._max_keys = max_keys
        self._clock = clock
        self._lock = Lock()
        self._buckets: dict[str, _Bucket] = {}
        self._last_sweep = float("-inf")

    def _prune(self, key: str, now: float) -> None:
        bucket = self._buckets[key]
        cutoff = now - bucket.window_seconds
        while bucket.timestamps and bucket.timestamps[0] <= cutoff:
            bucket.timestamps.popleft()
        if not bucket.timestamps:
            del self._buckets[key]

    def _sweep(self, now: float) -> None:
        for key in list(self._buckets):
            self._prune(key, now)
        self._last_sweep = now

    def check(self, rules: list[Rule]) -> None:
        with self._lock:
            now = self._clock()
            if now - self._last_sweep >= 1:
                self._sweep(now)
            waits = []
            for rule in rules:
                if rule.key in self._buckets:
                    self._prune(rule.key, now)
                bucket = self._buckets.get(rule.key)
                if bucket and len(bucket.timestamps) >= rule.limit:
                    waits.append(
                        max(1, ceil(bucket.timestamps[0] + rule.window_seconds - now))
                    )
            if waits:
                raise LimitExceeded(max(waits))
            missing = sum(rule.key not in self._buckets for rule in rules)
            if len(self._buckets) + missing > self._max_keys:
                self._sweep(now)
                missing = sum(rule.key not in self._buckets for rule in rules)
                if len(self._buckets) + missing > self._max_keys:
                    raise LimiterCapacity()
            for rule in rules:
                if rule.key not in self._buckets:
                    self._buckets[rule.key] = _Bucket(rule.window_seconds, deque())
                self._buckets[rule.key].timestamps.append(now)
