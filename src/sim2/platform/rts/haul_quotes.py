"""Forecast physical shipments using only the issuer's stock and visible traffic."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ...world.rts.scenario import Resource

if TYPE_CHECKING:
    from .engine import Game
    from .state import Squad


def hauling(unit: Squad, target: str, resource: str, recipient: str = "") -> bool:
    job = unit.job
    return bool(job and not unit.replacement and job.kind == "haul" and job.target == target
                and job.details["resource"] == resource and job.details["phase"] != "return"
                and (not recipient or job.details.get("recipient") == recipient))


def guard_relief_quotes(game: Game, faction: str, units: dict[str, dict]) -> dict[str, dict]:
    own = [unit for unit in game.state.squads.values() if unit.faction == faction]
    visible = set(units)
    now, interval = game.state.second, game.scenario.ration_seconds
    result = {}
    for guard in own:
        if guard.kind != "guard" or guard.leg:
            continue
        if guard.stance != "guard" and not (guard.job and guard.job.kind == "guard" and guard.job.target == guard.node):
            continue
        shortage = units[guard.id]["supply"]["shortage_at"]
        if (shortage is None or shortage - now > 2 * interval
                or any(hauling(unit, guard.node, "grain", guard.id) for unit in own)):
            continue
        result[guard.id] = shipment_quotes(game, own, guard.node, "grain", 1, visible)
    return result


def missed_relief_return(game: Game, unit: Squad, visible_units: set[str] | None) -> dict:
    job = unit.job
    if (unit.blocked_reason != "awaiting_recipient" or unit.leg or unit.replacement
            or not job or job.kind != "haul" or job.finish is not None or job.details["phase"] != "drop"):
        return {}
    if job.details["resource"] != "grain" or not (grain := unit.cargo.get("grain", 0)):
        return {}
    guard = game.state.squads.get(job.details.get("recipient", ""))
    if not guard or guard.kind != "guard" or guard.faction != unit.faction:
        return {}
    if (guard.node == unit.node and not guard.leg
            or guard.leg and guard.leg.destination == unit.node
            or guard.job and guard.job.target == unit.node
            or guard.replacement and guard.replacement.parameters.get("target") == unit.node):
        return {}
    home = game.scenario.factions[unit.faction].home
    preferred = job.details.get("return_node") or home
    for site in dict.fromkeys((preferred, home)):
        if not game.economy.can_stock(unit.faction, site):
            continue
        room = game.economy.storage_room(unit.faction, site)
        if room is not None and room < grain:
            continue
        route = game.navigation.route(unit, site, visible_units=visible_units)
        if route is None:
            continue
        parameters = {"resource": "grain", "amount": grain}
        action = "unload"
        if site != unit.node:
            action = "haul"
            parameters.update(source=unit.node, target=site, already_loaded=True)
        return {"recipient": guard.id, "return_node": site, "grain": grain, "route": route.edges,
                "draft": {"action": action, "object_id": unit.id, "replaces": job.command_id,
                          "parameters": parameters}}
    return {}


def shipment_quotes(game: Game, units: list[Squad], target: str, resource: Resource,
                    demand: int, visible_units: set[str] | None) -> dict[str, dict]:
    eco, nav = game.economy, game.navigation
    transfer, now = game.scenario.transfer_time(resource), game.state.second
    result = {}
    for unit in units:
        if (unit.kind == "guard" or unit.leg or unit.replacement or unit.dispatch
                or unit.job and unit.job.kind != "collect"):
            continue
        carried, room = unit.cargo.get(resource, 0), eco.cargo_room(unit, resource)
        if carried:
            sources = [(unit.node, carried)]
        elif room:
            sources = [(node, eco.stock(unit.faction, node, resource)) for node in game.state.stocks
                       if node != target and eco.stock(unit.faction, node, resource) and eco.can_stock(unit.faction, node)]
        else:
            continue
        choices = []
        for source, stocked in sources:
            pickup = nav.route(unit, source, visible_units=visible_units)
            if pickup is None:
                continue
            depart = pickup.arrival + (0 if carried else transfer)
            drop = nav.route(unit, target, origin=source, start=depart, visible_units=visible_units)
            if drop is None:
                continue
            choices.append({"source": source, "amount": min(demand, stocked, carried or room),
                            "already_loaded": bool(carried), "seconds": drop.arrival + transfer - now,
                            "pickup_route": pickup.edges, "delivery_route": drop.edges})
        if choices:
            result[unit.id] = min(choices, key=lambda item: (-item["amount"], item["seconds"]))
    return result
