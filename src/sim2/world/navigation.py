from __future__ import annotations

from collections import deque
import heapq
import math
from typing import Any


def configured_location_tags(store: Any, group: str) -> set[str]:
    """Read one semantic location tag group declared by the instance package.

    Tag names are world content, so a group the world does not declare is empty:
    the engine never assumes a tag such as ``safe`` or ``health_service``.  The
    ``location.*`` conditions read the same ``rules.location_tag_groups``, so a
    resolver and the condition checked on arrival rest on one declaration.
    """

    rules = store.repositories.metadata.get("rules", {}) or {}
    configured = (rules.get("location_tag_groups", {}) or {}).get(group, ())
    values = configured if isinstance(configured, (list, tuple, set)) else [configured]
    return {str(item) for item in values}


def location_is_open(location: dict[str, Any] | None) -> bool:
    """Return whether a configured location may currently be entered.

    Worlds can close a place by setting ``initial_state.open: false`` or
    ``initial_state.closed: true``.  This is generic topology state: the
    engine does not know why the quay, marsh or a proposed location is shut.
    """

    if not isinstance(location, dict):
        return False
    state = location.get("initial_state") if isinstance(location.get("initial_state"), dict) else {}
    if state.get("open") is False or state.get("closed") is True:
        return False
    return True


def _route_edge_distance(location: dict[str, Any], neighbor_id: str) -> float:
    """Return one configured edge's distance, falling back to one unit.

    ``routes`` remains the topology and ``route_distances`` is optional edge
    data.  Keeping the two fields separate lets existing content use a simple
    list while new worlds can give each connection a different length.
    Invalid or missing values intentionally fall back to one unit; package
    validation reports malformed authored values before an instance starts.
    """

    distances = location.get("route_distances")
    if isinstance(distances, dict):
        value = distances.get(str(neighbor_id))
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)) and float(value) > 0:
            return float(value)
    return 1.0


def route_edge_distance(store: Any, origin_id: str, destination_id: str) -> float:
    """Read one authored edge distance without traversing alternate routes."""

    try:
        location = store.repositories.entities.get_entity(str(origin_id))
    except KeyError:
        return 1.0
    return _route_edge_distance(location, str(destination_id))


def bound_location_with_state(store: Any, origin: str | None, binding: str) -> str | None:
    """Resolve a declared nearby service that a character can actually reach."""
    parts = binding.split(":")
    if not origin or len(parts) != 3 or parts[0] != "nearest_active_location":
        return None
    _, flag, limit = parts
    if not flag.isidentifier() or not limit.isdecimal() or not 0 < int(limit) <= 120:
        return None
    places = store.repositories.entities.locations_with_state_flag(flag)
    if not places:
        return None
    reachable = set(reachable_locations(store, origin)) | {origin}
    distances = [(route_minutes(store, origin, place), place) for place in places if place in reachable]
    distance, place = min(distances, default=(int(limit) + 1, None))
    return place if distance <= int(limit) else None


def active_route_stop(store: Any, origin: str | None, binding: str) -> str | None:
    """Choose an open service linking both ends, with each leg shorter than a direct trip."""
    parts = binding.split(":")
    if len(parts) != 4 or not parts[1].isidentifier() or origin != parts[2] or origin == parts[3]:
        return None
    _, flag, start, end = parts
    stops = store.repositories.entities.locations_with_state_flag(flag)
    if not stops:
        return None
    try:
        departure = store.repositories.entities.get_entity(start)
        destination = store.repositories.entities.get_entity(end)
    except KeyError:
        return None
    if not location_is_open(departure) or not location_is_open(destination) or end not in departure.get("routes", ()):
        return None
    candidates = []
    direct = route_minutes(store, start, end)
    for stop in stops:
        if stop not in departure["routes"] or stop in (start, end):
            continue
        links = store.repositories.entities.get_entity(stop).get("routes", ())
        if start in links and end in links:
            first = route_minutes(store, start, stop)
            second = route_minutes(store, stop, end)
            if max(first, second) < direct:
                candidates.append((first + second, first, stop))
    return min(candidates)[2] if candidates else None


def route_distance(store: Any, origin_id: str | None, destination_id: str | None) -> float:
    """Find the shortest weighted route distance in configured distance units."""

    if not origin_id or not destination_id or str(origin_id) == str(destination_id):
        return 0.0
    origin, destination = str(origin_id), str(destination_id)
    queue: list[tuple[float, str]] = [(0.0, origin)]
    distances: dict[str, float] = {origin: 0.0}
    while queue:
        current_distance, current = heapq.heappop(queue)
        if current_distance > distances.get(current, float("inf")):
            continue
        if current == destination:
            return current_distance
        try:
            location = store.repositories.entities.get_entity(current)
        except KeyError:
            continue
        if current != origin and not location_is_open(location):
            continue
        for neighbor in location.get("routes", []) or []:
            neighbor_id = str(neighbor)
            try:
                neighbor_entity = store.repositories.entities.get_entity(neighbor_id)
            except KeyError:
                neighbor_entity = {}
            if not location_is_open(neighbor_entity):
                continue
            edge_distance = _route_edge_distance(location, neighbor_id)
            candidate = current_distance + edge_distance
            if candidate < distances.get(neighbor_id, float("inf")):
                distances[neighbor_id] = candidate
                heapq.heappush(queue, (candidate, neighbor_id))
    # Preserve the old behavior for an unreachable destination: the caller
    # will reject the route through the Action preconditions, while duration
    # projection stays finite and useful for diagnostics.
    return 1.0


def _configured_travel_rules(store: Any) -> dict[str, Any]:
    rules = store.repositories.metadata.config_fields("rules", "travel")
    travel = rules.get("travel", {})
    return dict(travel) if isinstance(travel, dict) else {}


def generic_player_travel_enabled(store: Any) -> bool:
    """Resolve the player travel policy, including older world saves."""

    mode = _configured_travel_rules(store).get("player_route_mode")
    if mode is not None:
        return mode == "generic"
    setting = store.repositories.metadata.get("setting", {}) or {}
    return not (setting.get("ui") or {}).get("explicit_travel")


def movement_speed(
    store: Any, agent: dict[str, Any] | None = None, parameters: dict[str, Any] | None = None,
    *, travel_rules: dict[str, Any] | None = None,
) -> float:
    """Resolve an actor's configured movement speed.

    Speed is content data.  A package may declare an agent state attribute and
    a transport parameter/state key in ``rules.travel``.  A transport entity
    can expose the configured ``transport_speed_field`` in its top-level data
    or ``initial_state``.  If neither exists, one speed unit is used, so route
    distance still deterministically converts to time.
    """

    travel = _configured_travel_rules(store) if travel_rules is None else travel_rules
    default_speed = travel.get("default_speed", 1.0)
    try:
        speed = float(default_speed)
    except (TypeError, ValueError):
        speed = 1.0
    speed = speed if math.isfinite(speed) and speed > 0 else 1.0
    agent = agent if isinstance(agent, dict) else {}
    state = agent.get("initial_state") if isinstance(agent.get("initial_state"), dict) else {}
    parameters = parameters if isinstance(parameters, dict) else {}

    transport_key = str(travel.get("transport_parameter") or "")
    state_transport_key = str(travel.get("transport_state_key") or "")
    transport_id = (parameters.get(transport_key) if transport_key else None) or (state.get(state_transport_key) if state_transport_key else None)
    speed_field = str(travel.get("transport_speed_field") or "")
    actor_speed: float | None = None
    if agent_speed_key := travel.get("agent_speed_attribute"):
        candidate = state.get(str(agent_speed_key))
        if isinstance(candidate, (int, float)) and not isinstance(candidate, bool) and math.isfinite(float(candidate)) and float(candidate) > 0:
            actor_speed = float(candidate)
            speed = actor_speed

    transport_speed: float | None = None
    if transport_id:
        try:
            transport = store.repositories.entities.get_entity(str(transport_id))
        except KeyError:
            transport = {}
        transport_state = transport.get("initial_state") if isinstance(transport.get("initial_state"), dict) else {}
        if speed_field:
            candidate = transport.get(speed_field, transport_state.get(speed_field))
            if isinstance(candidate, (int, float)) and not isinstance(candidate, bool) and math.isfinite(float(candidate)) and float(candidate) > 0:
                transport_speed = float(candidate)
    if transport_speed is not None:
        if str(travel.get("transport_speed_mode") or "absolute") == "multiplier":
            speed = (actor_speed or speed) * transport_speed
        else:
            # A selected vehicle's speed is an absolute movement speed by
            # default. Worlds that model vehicles as bonuses can opt into the
            # declarative multiplier mode above.
            speed = transport_speed
    return speed


def route_minutes(store: Any, origin_id: str | None, destination_id: str | None, *, agent: dict[str, Any] | None = None, parameters: dict[str, Any] | None = None) -> int:
    """Convert weighted route distance to actor-specific simulated minutes."""

    return travel_minutes_for_distance(store, route_distance(store, origin_id, destination_id), agent=agent, parameters=parameters)


def travel_minutes_for_distance(store: Any, distance: float, *, agent: dict[str, Any] | None = None,
                                parameters: dict[str, Any] | None = None) -> int:
    """Convert a proposed or existing route distance using the travel rules."""

    if distance <= 0:
        return 0
    rules = store.repositories.metadata.config_fields("rules", "travel", "route_minutes_per_hop")
    travel = rules.get("travel")
    travel = travel if isinstance(travel, dict) else {}
    per_distance = travel.get("minutes_per_distance", rules.get("route_minutes_per_hop", 1))
    try:
        per_distance_value = float(per_distance)
    except (TypeError, ValueError):
        per_distance_value = 1.0
    if not math.isfinite(per_distance_value) or per_distance_value <= 0:
        per_distance_value = 1.0
    return max(1, int(round(distance * per_distance_value / movement_speed(store, agent, parameters, travel_rules=travel))))


def nearest_safe_location(store: Any, origin_id: str | None) -> str | None:
    """Return the nearest configured safe location reachable from origin."""

    if not origin_id:
        return None
    queue: deque[str] = deque([str(origin_id)])
    visited = {str(origin_id)}
    while queue:
        current_id = queue.popleft()
        try:
            location = store.repositories.entities.get_entity(current_id)
        except KeyError:
            continue
        safe_tags = configured_location_tags(store, "safe")
        public_safe = bool((store.repositories.metadata.get("rules", {}) or {}).get("public_locations_are_safe", True))
        if location_is_open(location) and (
            bool(location.get("safe", False))
            or (public_safe and location.get("public", False) is True)
            or set(location.get("tags", []) or []) & safe_tags
        ):
            return current_id
        for neighbor_id in location.get("routes", []) or []:
            neighbor_id = str(neighbor_id)
            if neighbor_id in visited:
                continue
            try:
                neighbor = store.repositories.entities.get_entity(neighbor_id)
            except KeyError:
                continue
            if neighbor.get("entity_type") != "location" or not location_is_open(neighbor):
                continue
            visited.add(neighbor_id)
            queue.append(neighbor_id)
    return None


def resource_is_at_location(store: Any, resource_id: str | None, location_id: str | None) -> bool:
    """Return whether a stock entity is physically at the actor's location."""

    if not resource_id:
        return True
    try:
        entity = store.repositories.entities.get_entity(str(resource_id))
    except KeyError:
        return False
    state = entity.get("initial_state") if isinstance(entity.get("initial_state"), dict) else {}
    entity_location = state.get("location_id") or entity.get("location_id")
    return str(entity_location or "") == str(location_id or "")


def nearest_resource_node(store: Any, origin_id: str | None) -> dict[str, str] | None:
    """Find the nearest configured, non-empty resource or material node."""

    if not origin_id:
        return None
    rules = store.repositories.metadata.get("rules", {}) or {}
    entity_types = {str(item) for item in (rules.get("resource_entity_types", ["resource", "material"]) or [])}
    protected_key = str(rules.get("resource_protected_state", "protected"))
    queue: deque[tuple[str, int]] = deque([(str(origin_id), 0)])
    visited = {str(origin_id)}
    while queue:
        current_id, _ = queue.popleft()
        for entity in store.repositories.entities.entities_at_location(current_id):
            if entity.get("entity_type") not in entity_types:
                continue
            state = entity.get("initial_state") if isinstance(entity.get("initial_state"), dict) else {}
            amount = entity.get("amount")
            if amount is None:
                amount = state.get("quantity", state.get("amount", 0))
            if isinstance(amount, (int, float)) and float(amount) > 0 and not state.get(protected_key):
                return {"resource_tag": str(entity.get("id")), "location_id": current_id}
        try:
            location = store.repositories.entities.get_entity(current_id)
        except KeyError:
            continue
        for neighbor_id in location.get("routes", []) or []:
            neighbor_id = str(neighbor_id)
            if neighbor_id in visited:
                continue
            try:
                neighbor = store.repositories.entities.get_entity(neighbor_id)
            except KeyError:
                continue
            if not location_is_open(neighbor):
                continue
            visited.add(neighbor_id)
            queue.append((neighbor_id, 0))
    return None


def nearest_location_with_tag(store: Any, origin_id: str | None, tags: set[str]) -> str | None:
    """Return the nearest location carrying one of the configured service tags."""

    if not origin_id or not tags:
        return None
    queue: deque[str] = deque([str(origin_id)])
    visited = {str(origin_id)}
    while queue:
        current_id = queue.popleft()
        try:
            location = store.repositories.entities.get_entity(current_id)
        except KeyError:
            continue
        if set(location.get("tags", []) or []) & set(tags):
            return current_id
        for neighbor_id in location.get("routes", []) or []:
            neighbor_id = str(neighbor_id)
            if neighbor_id in visited:
                continue
            try:
                neighbor = store.repositories.entities.get_entity(neighbor_id)
            except KeyError:
                continue
            if not location_is_open(neighbor):
                continue
            visited.add(neighbor_id)
            queue.append(neighbor_id)
    return None


def reachable_locations(store: Any, origin_id: str | None) -> set[str]:
    """Return all locations reachable through configured routes."""

    if not origin_id:
        return set()
    queue: deque[str] = deque([str(origin_id)])
    visited = {str(origin_id)}
    while queue:
        current_id = queue.popleft()
        try:
            location = store.repositories.entities.get_entity(current_id)
        except KeyError:
            continue
        for neighbor_id in location.get("routes", []) or []:
            neighbor_id = str(neighbor_id)
            if neighbor_id in visited:
                continue
            try:
                neighbor = store.repositories.entities.get_entity(neighbor_id)
            except KeyError:
                continue
            if not location_is_open(neighbor):
                continue
            visited.add(neighbor_id)
            queue.append(neighbor_id)
    return visited
