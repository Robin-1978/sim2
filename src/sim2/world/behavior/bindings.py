"""Materialize a single operation or a travel-and-operation binding."""

from __future__ import annotations

from typing import Any

from ...dsl.expressions import BinaryExpression, ExpressionSyntaxError, LiteralExpression, ReferenceExpression, bind_condition_parameters, parse_expression


def departure_conditions(preconditions: list[str], destination: str | None, parameters: dict[str, Any] | None = None) -> list[str]:
    """Travel satisfies only an exact equality with the route's destination."""
    preconditions = [bind_condition_parameters(check, parameters or {}) for check in preconditions]
    if not destination:
        return list(preconditions)
    here = ReferenceExpression("actor.state.location_id")
    there = ReferenceExpression(destination) if destination.startswith("context.") else LiteralExpression(destination)
    arrival = (BinaryExpression("==", here, there), BinaryExpression("==", there, here))
    result = []
    for condition in preconditions:
        try:
            if parse_expression(condition) in arrival:
                continue
        except ExpressionSyntaxError:
            # Leave the original predicate for normal package validation.
            pass
        result.append(condition)
    return result


def expand_behavior_binding(definition: dict[str, Any]) -> dict[str, Any]:
    binding = definition.get("binding")
    if binding is None:
        return definition
    nodes = []
    if location := binding.get("location"):
        nodes.append({
            "type": "action", "action_id": binding["travel_action"],
            "parameters": {"location_id": location},
        })
    nodes.append({
        "type": "action", "action_id": binding["action_id"],
        "parameters": dict(binding.get("parameters") or {}),
    })
    return {key: value for key, value in definition.items() if key != "binding"} | {"nodes": nodes}
