"""Evaluate authored routes against the locations supplied by the caller."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
import heapq
import math
from typing import Any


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


def distance_for_edge(location: dict[str, Any], neighbor_id: str) -> float:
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


def weighted_route_distance(
    origin_id: str | None, destination_id: str | None, get_location: Callable[[str], dict[str, Any]],
) -> float:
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
            location = get_location(current)
        except KeyError:
            continue
        if current != origin and not location_is_open(location):
            continue
        for neighbor in location.get("routes", []) or []:
            neighbor_id = str(neighbor)
            try:
                neighbor_entity = get_location(neighbor_id)
            except KeyError:
                neighbor_entity = {}
            if not location_is_open(neighbor_entity):
                continue
            edge_distance = distance_for_edge(location, neighbor_id)
            candidate = current_distance + edge_distance
            if candidate < distances.get(neighbor_id, float("inf")):
                distances[neighbor_id] = candidate
                heapq.heappush(queue, (candidate, neighbor_id))
    # Preserve the old behavior for an unreachable destination: the caller
    # will reject the route through the Action preconditions, while duration
    # projection stays finite and useful for diagnostics.
    return 1.0


def reachable_route_locations(origin_id: str | None, get_location: Callable[[str], dict[str, Any]]) -> set[str]:
    """Return all locations reachable through configured routes."""

    if not origin_id:
        return set()
    queue: deque[str] = deque([str(origin_id)])
    visited = {str(origin_id)}
    while queue:
        current_id = queue.popleft()
        try:
            location = get_location(current_id)
        except KeyError:
            continue
        for neighbor_id in location.get("routes", []) or []:
            neighbor_id = str(neighbor_id)
            if neighbor_id in visited:
                continue
            try:
                neighbor = get_location(neighbor_id)
            except KeyError:
                continue
            if not location_is_open(neighbor):
                continue
            visited.add(neighbor_id)
            queue.append(neighbor_id)
    return visited
