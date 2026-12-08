"""Resolve world-defined condition and Action context values.

The Runtime must not know that a particular package has food, oxygen, charge,
or another domain concept.  A package may expose literal context values and a
small set of generic resolvers; Actions and BT predicates then reference those
values through ``context.*``.
"""

from __future__ import annotations

from typing import Any, Callable

from ..infra.storage.store import WorldStore
from .execution_recipes import execution_recipe
from .institution_allocation import allocation_preflight
from .navigation import reachable_locations, resource_is_at_location
from .time import world_time_view


def execution_condition_context(
    store: WorldStore, canonical_id: Callable[[str], str | None], agent: dict[str, Any], action: dict[str, Any], parameters: dict[str, Any],
    target: dict[str, Any] | None, minute: int,
) -> dict[str, Any]:
    context = action_condition_context(
        store, agent, parameters, target, canonical_id=canonical_id,
        recent_event_types=recent_event_types(store), minute=minute,
    )
    context.update(_institution_action_context(store, action, parameters))
    if (
        action.get("duration", {}).get("mode") == "recipe_duration"
        or "recipe_inputs" in (action.get("costs", {}).get("reserve", {}) or {})
    ):
        recipe = execution_recipe(store, action, parameters.get("recipe_id")) or {}
        context["station_tags"] = list(recipe.get("station_tags") or [])
    return context

def _institution_action_context(store: WorldStore, action: dict[str, Any], parameters: dict[str, Any]) -> dict[str, Any]:
    """Expose declarative institution capacity to the condition engine."""

    for effect in action.get("effects", []) or []:
        if not isinstance(effect, dict) or str(effect.get("type") or effect.get("op") or "") != "institution_allocation":
            continue
        def resolve(value: Any) -> Any:
            if isinstance(value, str) and value.startswith("context."):
                return parameters.get(value.removeprefix("context."), value)
            return value
        institution = resolve(effect.get("institution"))
        pool_entity = resolve(effect.get("pool_entity"))
        subjects = resolve(effect.get("subjects"))
        if isinstance(subjects, str):
            subjects = [subjects]
        check = allocation_preflight(store, institution, pool_entity, subjects if isinstance(subjects, list) else None)
        return {
            "institution.allocation_possible": bool(check.get("possible")),
            "institution.allocation_available": check.get("available", 0.0),
            "institution.allocation_required": check.get("required", 0.0),
        }
    return {}

def calendar_context(store: Any, minute: int | None = None) -> dict[str, Any]:
    clock = world_time_view(store, minute)
    return {
        "day_phase": clock["day_phase"], "calendar_day": clock["day"], "minute_of_day": clock["minute_of_day"],
        "world_minute": clock["minute"],
    }


def conflict_context(store: Any, actor_id: str, participants: list[dict[str, Any]]) -> dict[str, Any]:
    rules = store.repositories.metadata.config_fields("rules", "conflict_relation_types")
    conflict_types = {str(item) for item in (rules.get("conflict_relation_types", ["conflict"]) or [])}
    participant_ids = {str(item.get("id")) for item in participants}
    for relation in store.repositories.entities.get_related_relationships(actor_id, limit=50):
        if str(relation.get("person")) not in participant_ids or str(relation.get("relation")) not in conflict_types:
            continue
        try:
            if float(relation.get("relation_strength", relation.get("value", 0)) or 0) < 0:
                return {"conflict": {"available": True}}
        except (TypeError, ValueError):
            continue
    return {"conflict": {"available": False}}


def action_condition_context(
    store: Any, agent: dict[str, Any], parameters: dict[str, Any],
    target: dict[str, Any] | None, *, canonical_id: Callable[[str], str | None],
    recent_event_types: list[str], minute: int | None = None,
    location: dict[str, Any] | None = None, known_destinations: set[str] | None = None,
) -> dict[str, Any]:
    """Project the same declared operands for action preview, start and settlement."""

    entities, memory = store.repositories.entities, store.repositories.memory

    def entity(identifier: Any) -> dict[str, Any]:
        try:
            return entities.get_entity(str(identifier)) if identifier else {}
        except KeyError:
            return {}

    state = agent.get("initial_state") or {}
    actor_id = str(agent.get("id") or "")
    location_id = state.get("location_id")
    current_location = entity(location_id) if location is None else location
    source_id = parameters.get("source_id")
    resolved_target = target or {}
    context = {
        "location_id": location_id,
        "destination_id": parameters.get("location_id") or parameters.get("destination_id"),
        "area_id": parameters.get("area_id"),
        "source_id": source_id,
        "item_id": parameters.get("item_id"),
        "object_id": parameters.get("object_id"),
        "inventory": agent.get("inventory") or {},
        "current_location": current_location,
        "location": current_location,
        "station": current_location,
        "station_tags": [],
        "current_object": entity(parameters.get("object_id")),
        "source": entity(source_id),
        "research_discoveries": memory.research_discoveries(str(source_id)) if source_id else [],
        "research_stage_status": memory.research_stage_status(actor_id, str(source_id)) if source_id else [],
        "mapped_areas": memory.explored_areas(actor_id),
        "researched_sources": memory.researched_sources(actor_id),
        "known_fact_keys": [item["fact_key"] for item in memory.list_knowledge_facts(actor_id, limit=1000) if item.get("fact_key")],
        "target": resolved_target,
        "target.visible": bool(resolved_target.get("visible")),
        "target.available": bool(resolved_target.get("available")),
        "danger": {"detected": "danger" in (state.get("conditions") or [])},
        "hostile_contact": "hostile_contact" in (state.get("conditions") or []),
        "target.refused": "target_refused" in (state.get("conditions") or []),
        "known_route_destinations": reachable_locations(store, location_id) if known_destinations is None else known_destinations,
        "recent_event_types": recent_event_types,
    }
    counterparty_id = parameters.get("counterparty_id")
    if isinstance(counterparty_id, str) and actor_id:
        counterparty_id = canonical_id(counterparty_id) or counterparty_id
        context["counterparty_trust"] = entities.relationship_strength(counterparty_id, actor_id, "trust")
    resource_ref = next((parameters[key] for key in ("resource_id", "target_resource", "resource", "resource_tag") if parameters.get(key)), None)
    if resource_ref:
        resource_id = str(canonical_id(str(resource_ref)) or resource_ref)
        resource = entity(resource_id)
        resource_state = resource.get("initial_state") if isinstance(resource.get("initial_state"), dict) else {}
        amount = float(resource_state.get("quantity", resource_state.get("amount", resource.get("amount", 0))) or 0)
        context.update({
            "resource_id": resource_id,
            "resource.amount": amount,
            "resource.available": amount > 0,
            "resource.here": resource_is_at_location(store, resource_id, location_id),
        })
    rules = store.repositories.metadata.config_fields("rules", "context_values", "context_resolvers", "item_groups")
    context.update(configured_context_values(rules, agent))
    context.update(calendar_context(store, minute))
    context["last_action_result"] = state.get("last_action_result")
    context["args"] = parameters
    for key, value in parameters.items():
        if isinstance(value, (str, int, float)):
            context.setdefault(str(key), value)
    return context


def configured_context_values(
    rules: dict[str, Any] | None,
    agent: dict[str, Any] | None = None,
    *,
    include_resolvers: bool = True,
) -> dict[str, Any]:
    rules = rules or {}
    agent = agent or {}
    configured = rules.get("context_values", {}) or {}
    # Values are read-only within a condition context. A shallow copy keeps
    # callers from mutating the stored mapping without paying a deep-copy cost
    # once per person and minute.
    result = dict(configured) if isinstance(configured, dict) else {}
    groups = rules.get("item_groups", {}) or {}
    inventory = agent.get("inventory", {}) or {}

    if not include_resolvers:
        return result
    resolvers = rules.get("context_resolvers", {}) or {}
    for name, raw in resolvers.items():
        if not isinstance(raw, dict):
            continue
        resolver = str(raw.get("type") or raw.get("resolver") or "")
        if resolver == "first_inventory_item":
            group = str(raw.get("group") or "")
            candidates = groups.get(group, []) if isinstance(groups, dict) else []
            result[str(name)] = next(
                (
                    str(item)
                    for item in (candidates or [])
                    if isinstance(inventory.get(str(item)), (int, float))
                    and float(inventory.get(str(item), 0) or 0) > 0
                ),
                None,
            )
    return result


def world_trigger_context(store: WorldStore) -> dict[str, Any]:
    entities = store.repositories.entities
    amounts = entities.resource_amounts()
    properties, _ = entities.sync_world_properties_from_resources(amounts)
    return {**properties, **amounts}


def recent_event_types(store: WorldStore, limit: int = 120) -> list[str]:
    return store.repositories.events.recent_event_types(store.repositories.metadata.world_minute(), limit)


def entity_for_context(store: WorldStore, entity_id: Any) -> dict[str, Any]:
    """Return a configured entity for a declarative condition context."""

    if not entity_id:
        return {}
    try:
        return store.repositories.entities.get_entity(str(entity_id))
    except KeyError:
        return {}
