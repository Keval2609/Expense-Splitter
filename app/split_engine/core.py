from app.split_engine.types import SplitType

def split(total: int, split_type: SplitType, spec: dict[int, int] | list[int]) -> dict[int, int]:
    if split_type == SplitType.EXACT:
        if not isinstance(spec, dict):
            raise ValueError("Exact split requires a dictionary of amounts")
        if sum(spec.values()) != total:
            raise ValueError("Exact amounts must sum to the total")
        return spec
    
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
    sorted_users = sorted(
        weights.keys(), 
        key=lambda u: (-remainders[u], u)
    )
    
    result = bases.copy()
    for i in range(leftover):
        result[sorted_users[i]] += 1
        
    return result
