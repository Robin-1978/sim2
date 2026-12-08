"""Select and pin a recipe version from the save's execution or definitions."""

from __future__ import annotations

from typing import Any

from ..infra.storage.store import WorldStore


def execution_recipe(store: WorldStore, action: dict[str, Any], recipe_id: Any) -> dict[str, Any] | None:
    if not isinstance(recipe_id, str) or not recipe_id:
        return None
    if "_recipe_snapshot" in action:
        recipe = action["_recipe_snapshot"]
        return recipe if recipe and recipe.get("id") == recipe_id else None
    return next((item for item in store.repositories.entities.get_definitions("recipe_def") if item.get("id") == recipe_id), None)


def pin_execution_recipe(
    store: WorldStore, action: dict[str, Any], parameters: dict[str, Any], bt_data: dict[str, Any],
) -> dict[str, Any]:
    recipe_id = parameters.get("recipe_id")
    if not isinstance(recipe_id, str) or not recipe_id or "_recipe_snapshot" in action:
        return action
    pinned = bt_data.get("recipe_snapshots")
    recipe = pinned.get(recipe_id) if pinned is not None else execution_recipe(store, action, recipe_id)
    return {**action, "_recipe_snapshot": recipe}
