from collections.abc import Iterable

from app.split_engine.types import SplitType

BASIS_POINTS_TOTAL = 10_000


def split(
    total: int,
    split_type: SplitType,
    spec: dict[int, int] | list[int],
) -> dict[int, int]:
    """Allocate an integer monetary amount (smallest currency unit) among participants.

    Args:
        total: Non-negative amount to split.
        split_type: How to split.
        spec: Depends on split_type:
            - EQUAL:      list of participant IDs
            - EXACT:      {user_id: amount}, amounts must sum to total
            - PERCENTAGE: {user_id: basis_points}, must sum to 10_000
            - SHARES:     {user_id: positive share count}

    Returns:
        {user_id: allocated_amount}, always summing exactly to total.
        The returned dict is always a new object, never the caller's spec.
    """
    if type(total) is not int:
        raise TypeError("Total amount must be an integer")
    if total < 0:
        raise ValueError("Total amount cannot be negative")
    if not isinstance(split_type, SplitType):
        raise TypeError("split_type must be a SplitType")

    if split_type == SplitType.EQUAL:
        if not isinstance(spec, list) or not spec:
            raise ValueError("Equal split requires a non-empty list of participants")
        _check_user_ids(spec)
        if len(set(spec)) != len(spec):
            raise ValueError("Participants must not have duplicates")
        return _split_by_weights(total, {user_id: 1 for user_id in spec})

    if split_type == SplitType.EXACT:
        _check_amount_dict(spec, "Exact split")
        if any(v < 0 for v in spec.values()):
            raise ValueError("Exact amounts cannot be negative")
        if sum(spec.values()) != total:
            raise ValueError("Exact amounts must sum to the total")
        return spec.copy()

    if split_type == SplitType.PERCENTAGE:
        _check_amount_dict(spec, "Percentage split")
        if any(v < 0 for v in spec.values()):
            raise ValueError("Percentage basis points cannot be negative")
        if sum(spec.values()) != BASIS_POINTS_TOTAL:
            raise ValueError(
                f"Percentage basis points must sum to {BASIS_POINTS_TOTAL}"
            )
        return _split_by_weights(total, spec)

    if split_type == SplitType.SHARES:
        _check_amount_dict(spec, "Shares split")
        if any(v <= 0 for v in spec.values()):
            raise ValueError("Shares must be positive integers")
        return _split_by_weights(total, spec)

    # Only reachable if a SplitType member is added without handling it here.
    raise NotImplementedError(f"Split type {split_type!r} is not implemented")


def _check_user_ids(user_ids: Iterable[object]) -> None:
    # type(...) is not int also rejects bool, which is an int subclass.
    if any(type(user_id) is not int for user_id in user_ids):
        raise TypeError("Participant IDs must be integers")


def _check_amount_dict(spec: object, label: str) -> None:
    if not isinstance(spec, dict) or not spec:
        raise ValueError(f"{label} requires a non-empty dictionary")
    _check_user_ids(spec)
    if any(type(v) is not int for v in spec.values()):
        raise TypeError("Split values must be integers")


def _split_by_weights(total: int, weights: dict[int, int]) -> dict[int, int]:
    """Allocate `total` proportionally to `weights` using the largest remainder method.

    Ties in remainder are broken by ascending user_id, so results are deterministic.

    Preconditions (enforced by `split`):
        - total is a non-negative int
        - weights is non-empty, with non-negative int values and a positive sum
    """
    total_weight = sum(weights.values())
    if total_weight <= 0:
        raise ValueError("Total weight must be positive")

    result: dict[int, int] = {}
    remainders: dict[int, int] = {}
    for user_id, weight in weights.items():
        # Pure integer arithmetic: no float rounding errors.
        result[user_id], remainders[user_id] = divmod(total * weight, total_weight)

    leftover = total - sum(result.values())
    if leftover == 0:
        return result

    # Hand out the leftover units to the largest remainders first.
    by_remainder = sorted(weights, key=lambda u: (-remainders[u], u))
    for user_id in by_remainder[:leftover]:
        result[user_id] += 1

    return result
