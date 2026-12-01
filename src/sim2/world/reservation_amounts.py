from __future__ import annotations

import math
from typing import Any

from ..dsl.evaluation import evaluate_tree
from ..dsl.expressions import Expression, ExpressionSyntaxError, parse_expression, reference_paths


def valid_reserve_quantity(value: Any) -> bool:
    if type(value) not in (int, float) or value <= 0:
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def reserve_formula(source: str) -> Expression:
    tree = parse_expression(source)
    if any(not path.startswith("world.") for path in reference_paths(tree)):
        raise ExpressionSyntaxError("reserve formulas can only reference world properties")
    return tree


def reservation_errors(reserve: dict[str, Any], parameters: Any) -> list[str]:
    errors = []
    for key, amount in reserve.items():
        field = f"costs.reserve.{key}"
        if key in {"resource_parameter", "item_parameter", "item_quantity_parameter"}:
            if not isinstance(parameters, dict) or not isinstance(amount, str) or amount not in parameters:
                errors.append(f"{field} must name a declared action parameter")
            if key == "item_quantity_parameter" and "item_parameter" not in reserve:
                errors.append(f"{field} requires item_parameter")
        elif key == "resource_amount":
            if "resource_parameter" not in reserve or not valid_reserve_quantity(amount):
                errors.append(f"{field} requires resource_parameter and a positive quantity")
        elif key == "recipe_inputs":
            continue
        elif isinstance(amount, dict):
            if not isinstance(amount.get("formula"), str) or set(amount) - {"formula", "scope"}:
                errors.append(f"{field} must declare a formula and optional scope")
                continue
            if amount.get("scope", "world") not in ("agent", "world"):
                errors.append(f"{field}.scope must be agent or world")
            try:
                reserve_formula(amount["formula"])
            except ExpressionSyntaxError as exc:
                errors.append(f"{field}: {exc}")
        elif not valid_reserve_quantity(amount) and not (
            isinstance(amount, str) and amount.startswith("world.") and amount != "world."
        ):
            errors.append(f"{field} requires a positive quantity, world price, or formula")
    return errors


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
