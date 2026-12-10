"""Scoped toll preparation and shipment forecasts for staffed crossings."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .haul_quotes import hauling, shipment_quotes
from .rights import bound_delivery, round_trip
from .state import Permit

if TYPE_CHECKING:
    from .engine import Game


def gate_logistics(game: Game, faction: str, units: dict[str, dict], relief: dict[str, dict]) -> dict:
    state, scenario = game.state, game.scenario
    own = [unit for unit in state.squads.values() if unit.faction == faction]
    visible = set(units)
    definition = scenario.factions[faction]
    operations = {}
    for edge_id, edge in scenario.edges.items():
        gate = edge.gate
        if not gate or not game.navigation.physical(edge_id):
            continue
        site = state.sites[gate]
        owner = game.territory.active_owner(gate)
        current = {p.buyer if owner == faction else p.seller: p.id for p in state.permits.values()
                   if faction in {p.buyer, p.seller} and p.seller == owner and p.edge == edge_id
                   and p.state in {"offered", "active"}}
        near = set(edge.ends)
        near.update(scenario.edges[approach].other(gate) for approach in game.navigation.adjacent[gate]
                    if game.navigation.physical(approach))
        traffic = [{"unit": unit["id"], "faction": unit["faction"], "at": unit["node"],
                    "crossing": (unit.get("leg") or {}).get("edge") == edge_id}
                   for unit in units.values() if unit["faction"] != faction and unit["kind"] == "wagon"
                   and (unit["node"] in near or (unit.get("leg") or {}).get("destination") == gate)]
        escorts = [unit for unit in own if unit.kind == "guard" and (
            unit.node == gate and unit.stance == "guard" or unit.job and unit.job.kind == "guard" and unit.job.target == gate)]
        selling = owner == faction or not owner and not site.controller and definition.preferred_gate == gate
        wood = game.economy.stock(faction, gate, "wood")
        can_stock = game.economy.can_stock(faction, gate)
        due = scenario.surety if selling else scenario.permit_fee
        funded = can_stock and wood >= due
        wood_in_transit = [u.id for u in own if hauling(u, gate, "wood") and not u.job.details.get("project")]
        wood_quotes = (shipment_quotes(game, own, gate, "wood", due - wood, visible)
                       if not funded and not wood_in_transit and can_stock else {})
        grain_quotes = {guard.id: relief[guard.id] for guard in escorts if guard.node == gate and guard.id in relief}
        trips = {}
        if owner and owner != faction and site.mode != "open" and not current:
            for wagon in own:
                if wagon.kind != "wagon":
                    continue
                terms = Permit(id="estimate", edge=edge_id, node=gate, seller=owner, buyer=faction,
                               proposed_by=faction, until=state.second + scenario.permit_seconds,
                               duration=scenario.permit_seconds, fee=scenario.permit_fee, deposit=scenario.surety)
                quote = round_trip(game, terms, wagon, False)
                if wagon.order_id:
                    assumed = terms.model_copy(update={"state": "active", "starts": state.second + 1,
                                                       "delivery_order": wagon.order_id, "units": [wagon.id]})
                    if cargo := bound_delivery(game, assumed, state.second + 1, visible):
                        quote["delivery"] = cargo["freight"]
                trips[wagon.id] = quote
        covered_post = max((units[guard.id]["supply"].get("shortage_at") or 0 for guard in escorts
                            if guard.node == gate and not guard.leg and not guard.hungry), default=0)
        operations[edge_id] = {"site": gate, "owner": owner, "mode": site.mode, "contested": site.contested,
                               "wood": wood, "escrow_required": due, "escrow_ready": funded,
                               "wood_in_transit": wood_in_transit, "wood_quotes": wood_quotes,
                               "grain_quotes": grain_quotes, "traffic": traffic,
                               "permits_by_party": current, "buyer_trips": trips,
                               "own_post": [unit.id for unit in escorts], "own_post_fed_until": covered_post or None}
    return operations
