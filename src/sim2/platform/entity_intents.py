"""Materialize a world's configured interactions in the entity creation transaction."""

import re

from ..bootstrap.offers import bind_entity_profile


class EntityIntentError(ValueError):
    pass


def register_entity_intents(store, entity_id: str, entity_type: str, proposal: dict, entity: dict) -> list[str]:
    repo = store.repositories.entities
    profiles = store.repositories.metadata.rules().get("entity_intents") or {}
    requested = proposal.get("interactions", [])
    if not isinstance(requested, list) or any(not isinstance(key, str) or key not in profiles for key in requested):
        raise EntityIntentError("interactions must name registered entity interaction profiles")
    source = {**(entity.get("initial_state") or {}), **entity}
    args = {"entity_id": entity_id, "entity_name": proposal["name"],
            "location_id": proposal.get("location_id") or source.get("location_id")}
    selected = []
    for name, profile in profiles.items():
        matches = (entity_type in profile["entity_types"]
                   and all(source.get(key) == value for key, value in profile.get("match", {}).items())
                   and not any(source.get(key) == value for key, value in profile.get("exclude", {}).items())
                   and all(args.get(key) for key in profile.get("requires_args", [])))
        if name in requested and not matches:
            raise EntityIntentError(f"interaction {name} does not apply to this entity")
        trigger = profile.get("auto_when") or {}
        automatic = profile.get("automatic") or (bool(trigger) and all(source.get(key) == v for key, v in trigger.items()))
        if matches and (automatic or name in requested):
            selected.append(profile)
    if not selected:
        return []
    if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", entity_id):
        raise EntityIntentError("interactive entities require a stable identifier")
    catalog = repo.behavior_catalog()
    actions = {row["id"]: row for row in repo.get_definitions("action_def")}
    locations = {row["id"] for row in repo.entities_of_type("location")}
    registered = []
    try:
        for profile in selected:
            grant = profile["grant_from"]
            if grant not in catalog or catalog.entries[grant].get("controller_only"):
                raise ValueError(f"unknown or private grant {grant}")
            offer, changed = bind_entity_profile(profile, args, actions, catalog.templates, locations)
            name = offer["id"]
            if name in catalog.entries or name in catalog.templates or name in registered:
                raise ValueError(f"interaction {name} already exists")
            if changed:
                actions[changed["id"]] = changed
                repo.put_definition("action_def", changed["id"], changed)
            repo.put_definition("offer_def", name, offer)
            registered.append(name)
    except (ValueError, TypeError, KeyError) as exc:
        raise EntityIntentError(f"invalid generated interaction: {exc}") from exc
    return registered
