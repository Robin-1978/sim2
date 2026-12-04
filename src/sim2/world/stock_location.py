from __future__ import annotations

from typing import Any


def stock_location_error(
    action: dict[str, Any], parameters: dict[str, Any], actor_location: str,
    repositories: Any, targets: Any,
) -> str:
    """Check the destination of a stock effect at preview and execution."""
    for effect in action.get("effects", []) or []:
        if not isinstance(effect, dict):
            continue
        kind = effect.get("type") or effect.get("op")
        if kind not in {"resource_transfer", "resource_withdrawal", "resource_take"}:
            continue
        reference = effect.get("resource_id") or effect.get("resource")
        if isinstance(reference, str) and reference.startswith("context."):
            reference = parameters.get(reference.removeprefix("context."))
        if not reference:
            continue
        resource_id = str(targets.canonical_id(str(reference)) or reference)
        if kind == "resource_transfer" and effect.get("source_resource"):
            currency = repositories.metadata.rules().get("currency") or {}
            accounts = currency.get("accounts") or []
            if resource_id in accounts and effect["source_resource"] in accounts:
                continue
        try:
            entity = repositories.entities.get_entity(resource_id)
        except KeyError:
            if kind == "resource_transfer":
                return "resource_transfer target must name an existing resource or material"
            continue
        if kind == "resource_transfer" and entity.get("entity_type") not in {"resource", "material"}:
            return f"resource_transfer target {reference} must name the stock, not its location"
        state = entity.get("initial_state")
        state = state if isinstance(state, dict) else {}
        resource_location = str(state.get("location_id") or entity.get("location_id") or "")
        if resource_location and resource_location != actor_location:
            return "the actor is not at the resource location"
    return ""
