"""Preserve package freight contracts while applying a save upgrade."""

from __future__ import annotations

import json
from collections.abc import Iterable
from copy import deepcopy
from hashlib import sha256
from typing import TYPE_CHECKING, Any

from ..behavior.offers import bind_offer
from ..world.action_variants import bind_action_kind

if TYPE_CHECKING:
    from ..persistence.store import WorldStore


LOAD = "freight_load"
CHECKOUT = ("freight_receive", "freight_return")
FREIGHT_ACTIONS = {LOAD, *CHECKOUT}


def _route_kinds(offers: Iterable[dict[str, Any]]) -> set[str]:
    kinds = set()
    for offer in offers:
        facts = offer.get("decision_facts")
        if not isinstance(facts, dict) or (facts.get("kind"), facts.get("stage")) != ("freight", "load"):
            continue
        operation = (offer.get("args") or {}).get("operation") or {}
        if isinstance(operation, dict) and operation.get("action") == LOAD:
            kind = (operation.get("params") or {}).get("kind")
            if isinstance(kind, str) and offer["id"] == f"carry_{kind}":
                kinds.add(kind)
    return kinds


def _checkout_terms(action: dict, kind: str) -> dict:
    bound = bind_action_kind(action, {"kind": kind})
    for key in ("status", "created_revision", "definition_version", "version"):
        bound.pop(key, None)
    return bound


def _retire_routes(store, current, proposed, offers, next_behaviors, agents, pending, previous_guards):
    entities = store.repositories.entities
    metadata = store.repositories.metadata
    retired = metadata.get("package_retired_freight", {}) or {}
    next_routes = _route_kinds(next_behaviors)
    next_ids = {row["id"] for row in next_behaviors}
    next_templates = {row["id"]: row for row in next_behaviors if row.get("template_only")}
    balance = metadata.world_properties()
    next_retired = {}
    removed = (_route_kinds(offers.values()) - next_routes) | retired.keys()
    if not removed:
        return next_retired
    current_templates = entities.behavior_catalog().templates
    for kind in sorted(removed):
        load_id = f"carry_{kind}"
        escrow = f"{load_id}_escrow"
        parcel = retired.get(kind)
        if parcel is None:
            effects = current.get(LOAD, {}).get("variants", {}).get(kind, {}).get("effects", [])
            parcel = next((effect["item"] for effect in effects if effect.get("type") == "inventory_add"), None)
            if parcel is None:
                raise ValueError(f"Cannot retire freight route {kind}: missing original cargo definition")
        versions = {kind, *previous_guards.get(kind, [])}
        pending_actors = {actor for actor, calls in pending.items() if any(k in versions for _, k in calls)}
        carriers = {
            actor["id"] for actor in agents if actor.get("inventory", {}).get(parcel, 0) > 0
        } | pending_actors
        draining = bool(carriers or balance.get(escrow, 0))
        if kind in next_routes and draining:
            raise ValueError(f"Cannot reopen freight route {kind} until its in-transit orders settle")

        checkout_offers = {
            offer_id: row for offer_id, row in offers.items()
            if any(offer_id == f"{load_id}_{suffix}" or offer_id.startswith(f"{load_id}_{suffix}_prior_")
                   for suffix in ("resume", "return"))
        }
        if draining:
            if (
                not carriers
                or not {f"{load_id}_resume", f"{load_id}_return"} <= checkout_offers.keys()
                or next_ids & checkout_offers.keys()
                or any(
                    row["bt"] not in next_templates or row["bt"] not in current_templates
                    or bind_offer(row, current_templates[row["bt"]])["nodes"]
                    != bind_offer(row, next_templates[row["bt"]])["nodes"]
                    for row in checkout_offers.values()
                )
            ):
                raise ValueError(f"Cannot retire freight route {kind}: package cannot settle its in-transit orders")
            for action in CHECKOUT:
                old = current.get(action, {})
                new = proposed.get(action, {})
                old_variants = old.get("variants", {})
                if not new or not versions <= old_variants.keys() or versions & new.get("variants", {}).keys():
                    raise ValueError(f"Cannot retire freight route {kind}: package cannot settle its in-transit orders")
                new.setdefault("variants", {}).update({version: old_variants[version] for version in sorted(versions)})
                if any(_checkout_terms(old, version) != _checkout_terms(new, version) for version in versions):
                    raise ValueError(f"Cannot retire freight route {kind}: {action} changes the in-transit terms")
            next_retired[kind] = parcel
        else:
            previous_guards.pop(kind, None)

        # Remove exact package-owned IDs. Old pinned activities retain their plans.
        obsolete = ({load_id} | (set(checkout_offers) if not draining else set())) - next_ids
        for offer_id in obsolete:
            entities.delete_offer(offer_id)
        if kind not in next_routes:
            for action in FREIGHT_ACTIONS - proposed.keys():
                if action in current and versions & current[action].get("variants", {}).keys():
                    row = deepcopy(current[action])
                    for version in versions:
                        row["variants"].pop(version, None)
                    entities.put_definition("action_def", action, row)
                    current[action] = row
        for actor in agents:
            previous = actor.get("initial_bt_ids", [])
            grants = [offer_id for offer_id in previous if offer_id not in obsolete]
            if draining and actor["id"] in carriers:
                grants = list(dict.fromkeys([*grants, *checkout_offers]))
            field = f"package_freight_{kind}"
            cleared = not draining and field in actor.get("initial_state", {})
            if cleared:
                actor["initial_state"].pop(field)
            if cleared or grants != previous:
                actor["initial_bt_ids"] = grants
                entities.put_agent(actor["id"], actor, actor["name"])
    if retired or next_retired:
        metadata.set("package_retired_freight", next_retired)
    return next_retired


def preserve_in_transit_terms(store: WorldStore, next_actions: list[dict], next_behaviors: list[dict]) -> None:
    """Keep the recorded loading terms available to carriers across upgrades."""

    entities = store.repositories.entities
    current = {row["id"]: row for row in entities.get_definitions("action_def")}
    proposed = {row["id"]: row for row in next_actions}
    if LOAD not in current and not store.repositories.metadata.get("package_retired_freight"):
        return
    offers = {row["id"]: row for row in entities.get_definitions("offer_def")}
    agents = entities.list_agents()
    pending = store.repositories.activity.active_action_kinds(FREIGHT_ACTIONS)
    previous_guards = store.repositories.metadata.get("package_freight_checkout", {}) or {}
    retired = _retire_routes(store, current, proposed, offers, next_behaviors, agents, pending, previous_guards)
    guards = {kind: previous_guards[kind] for kind in retired if kind in previous_guards}
    for kind, load in current.get(LOAD, {}).get("variants", {}).items():
        if kind in retired or not all(
            kind in source.get(action, {}).get("variants", {})
            for source in (current, proposed) for action in CHECKOUT
        ):
            continue
        field = f"package_freight_{kind}"
        guarded_kinds = set(previous_guards.get(kind, []))
        regular = [current[action]["variants"][kind] for action in CHECKOUT]
        desired = [proposed[action]["variants"][kind] for action in CHECKOUT]
        stripped = [
            {**row, "requires": [
                rule for rule in row.get("requires", []) if not rule.startswith(f"actor.state.{field} !=")
            ]}
            for row in regular
        ]
        if stripped != desired:
            parcel = next((effect["item"] for effect in load.get("effects", []) if effect.get("type") == "inventory_add"), None)
            carriers = [
                actor for actor in agents
                if parcel and not actor["initial_state"].get(field) and (
                    actor.get("inventory", {}).get(parcel, 0) > 0
                    or any(pending_kind == kind for _, pending_kind in pending.get(actor["id"], ()))
                )
            ]
            if carriers:
                digest = sha256(json.dumps(stripped, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]
                version = f"{kind}_prior_{digest}"
                guarded_kinds.add(version)
                grants = []
                for action, terms, suffix in zip(CHECKOUT, stripped, ("resume", "return")):
                    prior_offer = offers.get(f"carry_{kind}_{suffix}")
                    if prior_offer is None:
                        raise ValueError(f"missing freight continuation for in-transit cargo {kind}")
                    variant = deepcopy(terms)
                    variant["requires"].append(f"actor.state.{field} == '{version}'")
                    variant.setdefault("effects", []).append({"type": "attribute_set", "attribute": field, "value": ""})
                    proposed[action]["variants"][version] = variant
                    offer = deepcopy(prior_offer)
                    offer["id"] = f"{prior_offer['id']}_prior_{digest}"
                    offer["args"]["operation"]["params"]["kind"] = version
                    offer.setdefault("entry_conditions", []).append(f"actor.state.{field} == '{version}'")
                    entities.put_definition("offer_def", offer["id"], offer)
                    grants.append(offer["id"])
                for actor in carriers:
                    actor["initial_state"][field] = version
                    actor["initial_bt_ids"] = list(dict.fromkeys([*actor.get("initial_bt_ids", []), *grants]))
                    entities.put_agent(actor["id"], actor, actor["name"])
        if guarded_kinds:
            guards[kind] = sorted(guarded_kinds)
            next_load = proposed.get(LOAD, {}).get("variants", {}).get(kind)
            if next_load is not None:
                next_load.setdefault("effects", []).append({
                    "type": "attribute_set", "attribute": field, "value": "", "only_if_present": True,
                })
            for action in CHECKOUT:
                variants = proposed[action]["variants"]
                for version in guards[kind]:
                    if version not in variants:
                        variants[version] = current[action]["variants"][version]
                    variants[kind].setdefault("requires", []).append(f"actor.state.{field} != '{version}'")
    if guards or previous_guards or store.repositories.metadata.get("package_freight_checkout"):
        store.repositories.metadata.set("package_freight_checkout", guards)
