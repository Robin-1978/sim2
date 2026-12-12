"""Desktop travel and work estimates at the current world second."""

from __future__ import annotations

from .engine import Game
from .state import Squad


def desktop_timing(game: Game, faction: str, visible: set[str]) -> dict:
    scenario = game.scenario
    result = {
        "transfer": scenario.transfer_seconds, "collect": scenario.production_seconds,
        "transfer_by_resource": dict(scenario.transfer_seconds_by_resource),
        "collect_by_resource": dict(scenario.production_seconds_by_resource),
        "occupation": scenario.occupation_seconds,
        "yield": {"grain": scenario.grain_yield, "wood": scenario.camp_wood_yield,
                  "forest": scenario.forest_wood_yield},
        "depot": scenario.depot_seconds,
        "train": {kind: spec.training_seconds for kind, spec in scenario.units.items()},
        "survey": {key: spec.survey_seconds for key, spec in scenario.projects.items()},
        "profiles": [], "units": {}, "queue_at": {},
    }
    if not faction:
        return result
    units = [unit for unit in game.state.squads.values() if unit.faction == faction]
    for unit in units:
        edge = unit.queued_edge
        if edge and unit.blocked_reason == "busy":
            lane = game.navigation.lane(edge, unit.node)
            stalled = any(other.id in visible and other.leg and other.leg.blocked_since is not None
                          and game.navigation.lane(other.leg.edge, other.leg.origin) == lane
                          for other in game.state.squads.values())
            if not stalled:
                result["queue_at"][unit.id] = game.navigation.lane_time(
                    unit, edge, unit.node, game.state.second, visible)
    units.append(Squad(id="new_guard", faction=faction, kind="guard", node=scenario.factions[faction].home))
    requests = [(unit.id, unit, False) for unit in units]
    requests.extend((unit.id + "/survey", unit, True) for unit in units if unit.kind == "worker")
    profiles = {}
    for key, unit, surveying in requests:
        # Unit-bound permits and delivery assurances can admit just one wagon.
        lanes = tuple((origin, name, road.other(origin)) for name, road in scenario.edges.items()
                      for origin in road.ends
                      if game.navigation.access(unit, name, origin, game.state.second, survey=surveying).allowed)
        if lanes not in profiles:
            travel = {node: {node: 0} for node in scenario.nodes}
            direct = {node: {} for node in scenario.nodes}
            for origin, edge, target in lanes:
                duration = game.navigation.duration(edge, visible_units=visible)
                direct[origin][edge] = duration
                travel[origin][target] = min(duration, travel[origin].get(target, duration))
            for via in scenario.nodes:
                for row in travel.values():
                    if via in row:
                        for target, onward in travel[via].items():
                            length = row[via] + onward
                            row[target] = min(length, row.get(target, length))
            profiles[lanes] = len(result["profiles"])
            result["profiles"].append({"travel": travel, "direct": direct})
        result["units"][key] = profiles[lanes]
    return result
