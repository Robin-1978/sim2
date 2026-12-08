"""World property changes and their shared-resource projection."""

from __future__ import annotations

from typing import Any

from ..infra.storage.store import WorldStore
from ..world.properties import clamp_world_property, property_key


def world_property_key(store: WorldStore, ref: str) -> str:
    return property_key((store.repositories.metadata.get("rules", {}) or {}).get("world_property_labels", {}), ref)


def set_world_property(store: WorldStore, key: str, value: Any) -> dict[str, Any]:
    """Update one world property and its shared-resource projection atomically.

    A resource may also be exposed as a world property, for example
    ``village_food``.  The resource ledger remains the world quantity, while
    the property is the prompt/condition projection.  Updating only one side
    makes triggers, Agent context and God proposals disagree.
    """

    with store.transaction():
        properties = dict(store.repositories.metadata.get("world_properties", {}) or {})
        before = properties.get(str(key))
        labels = (store.repositories.metadata.get("rules", {}) or {}).get("world_property_labels", {})
        value = clamp_world_property(labels.get(key), value)
        properties[str(key)] = value
        store.repositories.metadata.set("world_properties", properties)
        projection = _sync_world_resource_projection(store, str(key), value)
        effect = {"world_property": str(key), "before": before, "after": value}
        if projection:
            effect["resource_projection"] = projection
        return effect


def _sync_world_resource_projection(store: WorldStore, key: str, value: Any) -> dict[str, Any] | None:
    """Keep a numeric shared resource equal to its world-property view."""

    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    try:
        entity = store.repositories.entities.get_entity(str(key))
    except KeyError:
        return None
    if entity.get("entity_type") != "resource":
        return None
    state = dict(entity.get("initial_state") or {})
    before = entity.get("amount", state.get("quantity", state.get("amount")))
    if not isinstance(before, (int, float)):
        return None
    if "amount" in entity:
        entity["amount"] = value
    else:
        state_key = "quantity" if "quantity" in state else "amount"
        state[state_key] = value
        entity["initial_state"] = state
    store.repositories.entities.put_entity(
        entity["id"],
        entity["entity_type"],
        entity["name"],
        {name: item for name, item in entity.items() if name not in {"id", "entity_type", "name"}},
    )
    return {"entity_id": entity["id"], "before": before, "after": value}
