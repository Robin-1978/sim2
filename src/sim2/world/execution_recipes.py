"""Select recipe snapshots for the parameters bound to an activity."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .bindings import context_parameter_name


def recipe_snapshots(
    steps: list[dict[str, Any]], bindings: dict[str, Any],
    *, recipes: Callable[[], list[dict[str, Any]]],
) -> dict[str, dict[str, Any]]:
    selected: set[str] = set()
    for step in steps:
        action = step.get("definition_snapshot") or {}
        parameters = step.get("parameters") or {}
        if (
            "recipe_id" in parameters
            or "recipe_id" in (action.get("parameters") or {})
            or "recipe_inputs" in ((action.get("costs") or {}).get("reserve") or {})
            or (action.get("duration") or {}).get("mode") == "recipe_duration"
        ):
            recipe_id = parameters.get("recipe_id")
            if name := context_parameter_name(recipe_id):
                recipe_id = bindings.get(name)
            if not isinstance(recipe_id, str) or not recipe_id:
                # A deferred binding can still select any currently defined recipe.
                return {row["id"]: row for row in recipes()}
            selected.add(recipe_id)
    if not selected:
        return {}
    return {row["id"]: row for row in recipes() if row["id"] in selected}
