"""Materialize a single operation or a travel-and-operation binding."""

from __future__ import annotations

from typing import Any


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
