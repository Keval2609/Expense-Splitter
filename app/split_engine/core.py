from app.split_engine.types import SplitType

def split(total: int, split_type: SplitType, spec: dict[int, int] | list[int]) -> dict[int, int]:
    if split_type == SplitType.EXACT:
        if not isinstance(spec, dict):
            raise ValueError("Exact split requires a dictionary of amounts")
        if sum(spec.values()) != total:
            raise ValueError("Exact amounts must sum to the total")
        return spec
    
    raise NotImplementedError(f"Split type {split_type} not implemented")
