"""Shared, content-neutral growth ledger for the Director, God and audits.

The ledger is derived only from persisted state: entities, definitions, rules
and events.  It knows the generic cells (place, verb, social, rule, resource)
but no world names.  A research source is deliberately not a structural cell,
so adding another archive cannot masquerade as world growth.
"""

from __future__ import annotations

from typing import Any

from ..infra.storage.store import WorldStore
from ..world.bindings import iter_behavior_actions
from ..world.growth_evidence import GrowthEvidence, growth_evidence_event_types, match_growth_evidence as match_receipts
from ..world.verbs import infer_behavior_verb, normalize_verb


def match_growth_evidence(store: WorldStore, plan: dict, spec: Any) -> GrowthEvidence:
    events = store.repositories.events.growth_events(
        growth_evidence_event_types(spec), after=plan.get("event_cursor", 0),
        start=plan["created_minute"], end=plan["expires_minute"],
    )
    return match_receipts(events, spec, plan_id=plan.get("plan_id", ""))


def _canonical_id(store: Any, value: Any) -> str:
    """Resolve a visible name or id without importing an upper-layer package."""

    raw = str(value or "").strip()
    if not raw:
        return ""
    row = store.repositories.entities.exact_entity_label(raw)
    return str(row["id"]) if row else raw

def growth_count(store: Any, cell: str, *, behavior_action: str | None = None, ledger: dict[str, Any] | None = None) -> int:
    """Count a plan's configured unit, or the default structural cell unit."""

    if cell == "verb" and behavior_action:
        definitions = store.repositories.entities.behavior_catalog()
        actions = {item["id"]: item for item in store.repositories.entities.get_definitions("action_def")}
        return sum(
            any(action.get("id") == behavior_action for action, _ in iter_behavior_actions(definition, actions, definitions))
            for definition in definitions.values()
            if definition.get("status", "active") == "active"
        )
    if ledger is None:
        ledger = build_growth_ledger(store)
    return int((ledger.get("cells", {}).get(cell) or {}).get("count", 0))


def growth_outcome_evidence(store: WorldStore, plan: dict[str, Any]) -> GrowthEvidence:
    """Find a committed use of content created after this plan opened."""

    cell = plan.get("target_cell")
    start = int(plan.get("created_minute", 0) or 0)
    expires = int(plan["expires_minute"])
    cursor = int(plan.get("event_cursor", 0) or 0)
    plan_id = plan.get("plan_id", "")
    spec = plan.get("evidence", "social_activity" if cell == "social" else None)
    if spec:
        return match_growth_evidence(store, plan, spec)
    events = store.repositories.events
    if cell == "verb":
        return events.first_generated_behavior_evidence(cursor, start, expires, plan.get("behavior_action"), plan_id)
    if cell == "place":
        return events.first_generated_location_evidence(cursor, start, expires, plan_id)
    if cell == "resource":
        rules = store.repositories.metadata.rules()
        resource_types = rules.get("resource_entity_types", ["resource", "material"]) or []
        return events.first_generated_resource_evidence(cursor, start, expires, resource_types, plan_id)
    if cell == "rule":
        return events.first_observed_rule_evidence(cursor, start, expires, plan_id)
    return GrowthEvidence()

def growth_outcome_event(store: WorldStore, plan: dict[str, Any]) -> int | None:
    return growth_outcome_evidence(store, plan).outcome


def build_growth_ledger(store: Any) -> dict[str, Any]:
    """Return the current structural surface plus dead or empty content."""

    entities = store.repositories.entities
    metadata = store.repositories.metadata
    rules = metadata.get("rules", {}) or {}
    resource_types = [str(item) for item in (rules.get("resource_entity_types", ["resource", "material"]) or [])]
    locations = entities.entities_of_type("location")
    factions = entities.entities_of_type("faction")
    resources = [item for kind in resource_types for item in entities.entities_of_type(kind)]
    behaviors = entities.get_definitions("bt_def")
    action_defs = {str(item.get("id")): item for item in entities.get_definitions("action_def")}
    world_rules = rules.get("world_rules", []) or []

    targeted_locations: set[str] = set()
    referenced_resources: set[str] = set()
    for behavior in behaviors:
        for node in behavior.get("nodes") or []:
            if not isinstance(node, dict) or str(node.get("type") or "") != "action":
                continue
            action = action_defs.get(str(node.get("action_id") or ""))
            if not action:
                continue
            parameters = node.get("parameters") if isinstance(node.get("parameters"), dict) else {}
            if any(isinstance(effect, dict) and str(effect.get("type") or "") == "location_set" for effect in (action.get("effects") or [])):
                raw = parameters.get("location_id")
                if raw and not str(raw).startswith("context."):
                    targeted_locations.add(_canonical_id(store, raw))
            resource_binding = (
                parameters.get("resource_id")
                or parameters.get("target_resource")
                or parameters.get("resource")
            )
            if resource_binding and not str(resource_binding).startswith("context."):
                referenced_resources.add(_canonical_id(store, resource_binding))
    for action in action_defs.values():
        for field in ("effects", "progress_effects"):
            for effect in action.get(field) or []:
                if not isinstance(effect, dict):
                    continue
                if str(effect.get("type") or effect.get("op") or "") not in {"world_resource_delta", "resource_transfer"}:
                    continue
                raw = effect.get("resource_id") or effect.get("resource")
                if raw:
                    referenced_resources.add(_canonical_id(store, raw))

    dynamic_location_ids: set[str] = set()
    dynamic_resource_ids: set[str] = set()
    for row in store.repositories.events.iter_records(("entity.created",)):
        payload = row["data"] or {}
        entity_id = str(payload.get("entity_id") or "")
        entity_type = str(payload.get("entity_type") or "")
        if not entity_id:
            continue
        if entity_type == "location":
            dynamic_location_ids.add(entity_id)
        elif entity_type in resource_types:
            dynamic_resource_ids.add(entity_id)

    dead: list[str] = []
    for location in locations:
        location_id = str(location.get("id") or "")
        if location_id in dynamic_location_ids and location_id not in targeted_locations:
            dead.append(f"{location.get('name') or location_id} (place: no behavior)")
    for resource in resources:
        resource_id = str(resource.get("id") or "")
        if resource_id in dynamic_resource_ids and resource_id not in referenced_resources:
            dead.append(f"{resource.get('name') or resource_id} (resource: no behavior)")

    verb_families = sorted({
        normalize_verb(behavior.get("verb")) or infer_behavior_verb(behavior, action_defs)
        for behavior in behaviors
    } - {"", "other"})
    cells = {
        "place": {"count": len(locations)},
        "verb": {"count": len(verb_families)},
        "social": {"count": len(factions) + entities.relationship_count() + len(store.repositories.social.active_institution_ids())},
        "rule": {"count": len(world_rules)},
        "resource": {"count": len(resources)},
    }
    empty_cells = [name for name, cell in cells.items() if int(cell.get("count", 0) or 0) <= 0]
    last = store.repositories.events.newest_minute((
        "definition.registered", "entity.created", "world.change.rule", "world.change.faction",
        "world.change.relationship", "institution.created", "institution.revised",
    ))
    evolution = metadata.get("evolution", {}) or {}
    evolution = evolution.get("evolution", evolution) if isinstance(evolution, dict) else {}
    stagnation = evolution.get("stagnation") if isinstance(evolution, dict) else {}
    return {
        "cells": cells,
        "empty_cells": empty_cells,
        "dead_content": dead,
        "verb_families": verb_families,
        "behavior_trees": len(behaviors),
        "last_structural_change": last,
        "growth_mode": str((stagnation or {}).get("growth") or "option"),
    }
