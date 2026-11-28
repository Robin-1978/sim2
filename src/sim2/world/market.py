from __future__ import annotations

import math


def market_quote(
    base: int, previous: int, available: float, target: float, *,
    responsiveness: float = 0.5, minimum_ratio: float = 0.6,
    maximum_ratio: float = 1.5, max_change_ratio: float = 0.1,
) -> int:
    """Calculate an integer price inside the market band and the per-quote limit."""

    pressure = 1 - max(0, available) / max(1, target)
    desired = base * (1 + responsiveness * pressure)
    floor = max(1, math.ceil(base * minimum_ratio), math.ceil(previous * (1 - max_change_ratio)))
    ceiling = min(math.floor(base * maximum_ratio), math.floor(previous * (1 + max_change_ratio)))
    return min(max(round(desired), floor), max(floor, ceiling))
