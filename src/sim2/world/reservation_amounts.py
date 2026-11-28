from __future__ import annotations

import math
from typing import Any

from ..dsl.evaluation import evaluate_tree
from ..dsl.expressions import Expression, ExpressionSyntaxError, parse_expression, reference_paths


def reserve_formula(source: str) -> Expression:
    tree = parse_expression(source)
    if any(not path.startswith("world.") for path in reference_paths(tree)):
        raise ExpressionSyntaxError("reserve formulas can only reference world properties")
    return tree


def reserve_amount(formula: str, world: dict[str, Any]) -> int | None:
    try:
        result = evaluate_tree(
            reserve_formula(formula),
            lambda path: world.get(path.removeprefix("world.")),
            lambda _path, key: world.get(key),
        )
    except (ExpressionSyntaxError, TypeError, ValueError, OverflowError):
        return None
    if type(result) not in (int, float) or isinstance(result, float) and not math.isfinite(result):
        return None
    if not 0 < result <= 2**53 or int(result) != result:
        return None
    return int(result)
