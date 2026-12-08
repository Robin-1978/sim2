from __future__ import annotations

from typing import Any

from ..world.actions.conditions import ConditionEngine
from ..world.navigation import location_is_open
from .navigation import route_edge_distance, route_minutes


def build_map_view(store: Any, *, viewer_id: str | None = None, observer: bool = False) -> dict[str, Any]:
    """Build a transport-neutral topology projection from SQLite world data.

    Locations and routes remain content data.  The client receives visible
    nodes, undirected edges and current occupants; it never reads package YAML
    or infers world-specific location names.
    """

    locations: list[dict[str, Any]] = []
    for row in store.repositories.entities.entities_of_type("location"):
        location = store.repositories.entities.get_entity(str(row["id"]))
        visibility = location.get("public", True)
        if visibility == "hidden":
            continue
        if not observer and viewer_id and not _player_can_see_location(store, viewer_id, location):
            continue
        position = location.get("map_position") or location.get("position")
        state = location.get("initial_state") if isinstance(location.get("initial_state"), dict) else {}
        is_open = location_is_open(location)
        locations.append({
            "id": str(location["id"]),
            "name": str(state.get("display_name") or location.get("name") or location["id"]),
            "tags": [str(item) for item in (location.get("tags") or [])],
            "visibility": visibility,
            "safe": bool(location.get("safe", False)),
            "open": is_open,
            "closed_reason": str(state.get("closed_reason") or "") if not is_open else "",
            "position": dict(position) if isinstance(position, dict) else None,
            "routes": [str(item) for item in (location.get("routes") or [])],
            "route_distances": {
                str(key): float(value)
                for key, value in (location.get("route_distances") or {}).items()
                if isinstance(value, (int, float)) and not isinstance(value, bool)
            },
            "occupants": [],
        })

    visible_ids = {item["id"] for item in locations}
    nodes = {item["id"]: item for item in locations}
    for agent in store.repositories.entities.list_agents():
        state = agent.get("initial_state") if isinstance(agent.get("initial_state"), dict) else {}
        location_id = str(state.get("location_id") or "")
        if location_id in nodes:
            nodes[location_id]["occupants"].append({
                "id": str(agent["id"]),
                "name": str(agent.get("name") or agent["id"]),
                "status": str(state.get("status") or "idle"),
                "active_behavior": state.get("active_behavior_id"),
            })

    edges: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for node in locations:
        for destination in node["routes"]:
            if destination not in visible_ids or destination == node["id"]:
                continue
            pair = tuple(sorted((node["id"], destination)))
            if pair in seen:
                continue
            seen.add(pair)
            distance = route_edge_distance(store, node["id"], destination)
            reverse_distance = route_edge_distance(store, destination, node["id"])
            # An authored reverse edge may carry the meaningful value when
            # only that side declares route_distances.
            if distance == 1.0 and reverse_distance != 1.0:
                distance = reverse_distance
            edges.append({
                "from": pair[0],
                "to": pair[1],
                "distance": distance,
                "minutes": route_minutes(store, pair[0], pair[1]),
            })

    edges.extend(_configured_map_links(store, visible_ids))
    return {
        "status": "ok",
        "world_id": store.repositories.metadata.get("world_id"),
        "world_minute": int(store.repositories.metadata.get("world_minute", 0)),
        "nodes": sorted(locations, key=lambda item: item["id"]),
        "edges": sorted(edges, key=lambda item: (item["from"], item["to"])),
        "viewer": "observer" if observer else viewer_id,
    }


def _configured_map_links(store: Any, visible_ids: set[str]) -> list[dict[str, Any]]:
    """Project special links whose travel is executed by authored Actions."""
    metadata = store.repositories.metadata
    rules = metadata.get("rules", {}) or {}
    links = (rules.get("travel") or {}).get("map_links") or []
    if not links:
        return []
    conditions = ConditionEngine(rules)
    world = metadata.get("world_properties", {}) or {}
    return [
        {
            "from": link["from"], "to": link["to"], "kind": link.get("kind", "special"),
            "minutes": link["minutes"],
        }
        for link in links
        if {link["from"], link["to"]} <= visible_ids and conditions.evaluate(link["when"], agent={}, world=world)
    ]


def _player_can_see_location(store: Any, viewer_id: str, location: dict[str, Any]) -> bool:
    """Keep the player map within public and personally known geography."""

    location_id = str(location.get("id") or "")
    try:
        agent = store.repositories.entities.get_agent(str(viewer_id))
    except KeyError:
        return False
    state = agent.get("initial_state") if isinstance(agent.get("initial_state"), dict) else {}
    if str(state.get("location_id") or "") == location_id:
        return True
    if location.get("public") is True:
        return True
    for fact in store.repositories.memory.list_knowledge_facts(str(viewer_id), limit=1000):
        key = str(fact.get("fact_key") or "")
        if location_id and location_id in key.split(":"):
            return True
        text = str(fact.get("fact") or "")
        if location_id and location_id in text:
            return True
    return False
