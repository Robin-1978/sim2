from __future__ import annotations

import math
from typing import Any

from ..dsl.evaluation import UNKNOWN, evaluate_tree
from ..dsl.expressions import Expression, ExpressionSyntaxError, numeric_formula, reference_paths


def valid_reserve_quantity(value: Any) -> bool:
    if type(value) not in (int, float) or value <= 0:
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _numeric_arg(value: Any, kind: str) -> bool:
    if type(value) not in (int, float) or kind == "integer" and type(value) is not int:
        return False
    return -2**53 <= value <= 2**53


def _formula_arg_spec(path: str, declarations: dict[str, Any]) -> dict[str, Any]:
    name = path.removeprefix("context.args.")
    raw = declarations.get(name) if isinstance(declarations, dict) else None
    spec = raw if isinstance(raw, dict) else {"type": raw}
    kind = spec.get("type")
    if not path.startswith("context.args.") or "." in name or kind not in ("number", "integer"):
        raise ExpressionSyntaxError(f"{path} requires a declared numeric Action parameter")
    for field in ("minimum", "maximum"):
        if field in spec and not _numeric_arg(spec[field], kind):
            raise ExpressionSyntaxError(f"parameters.{name}.{field} must be a finite {kind} in the exact numeric range")
    low, high = spec.get("minimum", -2**53), spec.get("maximum", 2**53)
    if low > high:
        raise ExpressionSyntaxError(f"parameters.{name} has inconsistent bounds")
    return spec


def reserve_formula(source: str, declarations: dict[str, Any] | None = None) -> Expression:
    tree = numeric_formula(source, ("world", "context"))
    for path in reference_paths(tree):
        if not path.startswith("world."):
            _formula_arg_spec(path, declarations or {})
    return tree


def cost_section_errors(costs: Any) -> list[str]:
    if not isinstance(costs, dict):
        return ["costs must be an object"]
    errors = []
    for section, value in costs.items():
        if section not in {"reserve", "per_minute", "on_success", "on_failure", "refund"}:
            errors.append(f"costs.{section} is unknown")
        elif not isinstance(value, dict):
            errors.append(f"costs.{section} must be an object")
        elif value and section in {"on_success", "on_failure", "refund"}:
            errors.append(f"costs.{section} is unsupported; use reserve and completion effects; failure releases the held inputs")
    return errors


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
                reserve_formula(amount["formula"], parameters if isinstance(parameters, dict) else {})
            except ExpressionSyntaxError as exc:
                errors.append(f"{field}: {exc}")
        elif not valid_reserve_quantity(amount) and not (
            isinstance(amount, str) and amount.startswith("world.") and amount != "world."
        ):
            errors.append(f"{field} requires a positive quantity, world price, or formula")
    return errors


def reserve_amount(
    formula: str, world: dict[str, Any], arguments: dict[str, Any] | None = None,
    declarations: dict[str, Any] | None = None,
) -> int | None:
    def resolve(path: str) -> Any:
        if path.startswith("world."):
            return world.get(path.removeprefix("world."))
        name = path.removeprefix("context.args.")
        spec = _formula_arg_spec(path, declarations or {})
        value = (arguments or {}).get(name)
        if _numeric_arg(value, spec["type"]) and spec.get("minimum", -2**53) <= value <= spec.get("maximum", 2**53):
            return value
        return UNKNOWN

    try:
        result = evaluate_tree(
            reserve_formula(formula, declarations), resolve,
            lambda _path, key: world.get(key),
            numeric=True, zero_division=UNKNOWN,
        )
    except (ExpressionSyntaxError, TypeError, ValueError, OverflowError):
        return None
    if type(result) not in (int, float) or isinstance(result, float) and not math.isfinite(result):
        return None
    if not 0 < result <= 2**53 or int(result) != result:
        return None
    return int(result)
