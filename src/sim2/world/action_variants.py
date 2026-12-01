"""Bind an authored Action variant before preview and execution snapshots."""

from __future__ import annotations

from typing import Any


def bind_action_kind(action: dict[str, Any], parameters: dict[str, Any]) -> dict[str, Any]:
    if "variants" not in action:
        return action
    variants = action["variants"]
    kind = parameters.get("kind")
    if (not isinstance(variants, dict) or not isinstance(kind, str)
            or not kind or kind.startswith("context.") or kind not in variants):
        raise ValueError(f"action {action.get('id')} requires a registered literal kind, got {kind!r}")
    entry = variants[kind]
    if not isinstance(entry, dict) or set(entry) - {"requires", "reserve", "effects", "interrupt_if", "result", "minutes", "description", "parameters", "parameter_defaults", "failure_result", "success_condition", "progress"}:
        raise ValueError(f"invalid variant {action.get('id')}.{kind}")
    for key, expected in (("requires", list), ("effects", list), ("reserve", dict), ("interrupt_if", str), ("result", str), ("description", str), ("parameters", dict), ("parameter_defaults", dict), ("failure_result", str), ("success_condition", str), ("progress", dict)):
        if key in entry and not isinstance(entry[key], expected):
            raise ValueError(f"invalid {key} on {action.get('id')}.{kind}")
    bound = {key: value for key, value in action.items() if key != "variants"}
    bound["bound_kind"] = kind
    if "parameters" in entry:
        if "kind" in entry["parameters"]:
            raise ValueError(f"{action.get('id')}.{kind} cannot redefine the kind selector")
        bound["parameters"] = {**(bound.get("parameters") or {}), **entry["parameters"]}
    if "parameter_defaults" in entry:
        bound["parameter_defaults"] = {**(bound.get("parameter_defaults") or {}), **entry["parameter_defaults"]}
    if "progress" in entry:
        bound["progress"] = entry["progress"]
    if "failure_result" in entry:
        bound["failure"] = {**bound["failure"], "result": entry["failure_result"]}
    if "success_condition" in entry:
        bound["success"] = {**bound["success"], "condition": entry["success_condition"]}
    if "description" in entry:
        bound["description"] = entry["description"]
    if "minutes" in entry:
        if type(entry["minutes"]) is not int or entry["minutes"] < 1:
            raise ValueError(f"{action.get('id')}.{kind}.minutes must be a positive integer")
        bound["duration"] = {"minutes": entry["minutes"]}
    for field in ("preconditions", "effects"):
        if field in action and not isinstance(action[field], list):
            raise ValueError(f"action {action.get('id')}.{field} must be a list")
    bound["preconditions"] = [*action.get("preconditions", []), *entry.get("requires", [])]
    costs = action.get("costs", {})
    if not isinstance(costs, dict) or not isinstance(costs.get("reserve", {}), dict):
        raise ValueError(f"action {action.get('id')} requires a reservation mapping")
    common = costs.get("reserve") or {}
    extra = entry.get("reserve") or {}
    if common.keys() & extra.keys():
        raise ValueError(f"variant {kind} repeats a common reservation")
    bound["costs"] = {**costs, "reserve": {**common, **extra}}
    bound["effects"] = [*action.get("effects", []), *entry.get("effects", [])]
    if result := entry.get("result"):
        success = bound.get("success", {})
        if not isinstance(success, dict):
            raise ValueError(f"action {action.get('id')} requires a success mapping")
        bound["success"] = {**success, "result": result}
    if condition := entry.get("interrupt_if"):
        failure = bound.get("failure")
        if not isinstance(failure, dict) or not isinstance(failure.get("condition"), str):
            raise ValueError(f"variant {kind} needs a base failure condition")
        bound["failure"] = {**failure, "condition": f"({failure['condition']}) or ({condition})"}
    return bound


def resolve_action_reference(actions: dict[str, dict[str, Any]], reference: Any) -> dict[str, Any]:
    """Resolve a guide's named action or its explicitly quoted kind."""
    if isinstance(reference, str):
        return bind_action_kind(actions.get(reference, {}), {})
    if isinstance(reference, dict) and set(reference) == {"action", "kind"} and isinstance(reference["action"], str):
        action = actions.get(reference["action"])
        if action and "variants" in action:
            return bind_action_kind(action, {"kind": reference["kind"]})
    raise ValueError("expected a registered action or an action with a literal kind")
