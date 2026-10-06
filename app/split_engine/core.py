from app.split_engine.types import SplitType


def split(
    total: int, split_type: SplitType, spec: dict[int, int] | list[int]
) -> dict[int, int]:
    if split_type == SplitType.EXACT:
        if not isinstance(spec, dict):
            raise ValueError("Exact split requires a dictionary of amounts")
        if any(v < 0 for v in spec.values()):
            raise ValueError("Exact amounts cannot be negative")
        if sum(spec.values()) != total:
            raise ValueError("Exact amounts must sum to the total")
        return spec

    elif split_type == SplitType.EQUAL:
        if not isinstance(spec, list) or len(spec) < 1:
            raise ValueError("Equal split requires a list of at least 1 participant")
        if len(set(spec)) != len(spec):
            raise ValueError("Participants must not have duplicates")
        weights = {u: 1 for u in spec}
        return _split_by_weights(total, weights)

    elif split_type == SplitType.PERCENTAGE:
        if not isinstance(spec, dict):
            raise ValueError("Percentage split requires a dictionary")
        if any(v < 0 for v in spec.values()):
            raise ValueError("Percentage basis points cannot be negative")
        if sum(spec.values()) != 10000:
            raise ValueError("Percentage basis points must sum to 10000")
        return _split_by_weights(total, spec)

    elif split_type == SplitType.SHARES:
        if not isinstance(spec, dict):
            raise ValueError("Shares split requires a dictionary")
        if any(w <= 0 for w in spec.values()):
            raise ValueError("Shares must be positive integers")
        return _split_by_weights(total, spec)

    raise NotImplementedError(f"Split type {split_type} not implemented")


def _split_by_weights(total: int, weights: dict[int, int]) -> dict[int, int]:
    total_weight = sum(weights.values())
    if total_weight == 0:
        if total != 0:
            raise ValueError("Total weight is 0 but total amount is > 0")
        return {u: 0 for u in weights}

    bases = {}
    remainders = {}
    for u, w in weights.items():
        # Using integer arithmetic to avoid float issues
        bases[u] = (total * w) // total_weight
        remainders[u] = (total * w) % total_weight

    leftover = total - sum(bases.values())

    # Sort users by remainder descending, then user_id ascending
    sorted_users = sorted(weights.keys(), key=lambda u: (-remainders[u], u))

    result = bases.copy()
    for i in range(leftover):
        result[sorted_users[i]] += 1

    return result
