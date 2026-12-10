"""Authorized forecasts and receipts for the physical use of road permits."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .state import Permit, Squad, require

if TYPE_CHECKING:
    from .engine import Game


def gate_obstacle(game: Game, permit: Permit) -> str:
    site = game.state.sites[permit.node]
    if site.contested:
        return "gate_contested"
    if site.controller != permit.seller:
        return "grantor_changed"
    if site.vacant_since is not None:
        return "grantor_unstaffed"
    return "" if game.navigation.physical(permit.edge) else "road_unbuilt_or_blocked"


def permit_status(game: Game, permit: Permit) -> tuple[str, str]:
    if permit.state != "active":
        return permit.state, ""
    if game.state.second < permit.starts:
        return "scheduled", ""
    reason = gate_obstacle(game, permit)
    return ("suspended", reason) if reason else ("active", "")


def permit_detail(game: Game, viewer: str, permit_id: str, unit_id: str, *, observer: bool = False) -> dict:
    permit = game.state.permits.get(permit_id)
    require(permit and (observer or viewer in {permit.buyer, permit.seller}), "unknown_permit")
    status, reason = permit_status(game, permit)
    response = {
        "id": permit.id, "version": permit.version, "second": game.state.second,
        "status": status, "suspension": reason, **contract_records(game, permit, viewer, observer),
    }
    if permit.delivery_order and permit.state == "offered":
        execute = game.state.second + 1
        assumed = permit.model_copy(update={"state": "active", "starts": permit.starts or execute})
        response["delivery_ready"] = (execute < permit.until and assumed.starts >= execute
                                      and not gate_obstacle(game, permit)
                                      and bool(bound_delivery(game, assumed, execute, None)))
    if not observer and viewer != permit.buyer:
        require(not unit_id, "requires_permit_buyer")
        return response
    unit = game.state.squads.get(unit_id) if unit_id else next((
        squad for squad in game.state.squads.values()
        if squad.faction == permit.buyer and squad.kind == "wagon" and (not permit.units or squad.id in permit.units)
    ), None)
    if unit_id:
        require(unit and unit.faction == permit.buyer and unit.kind == "wagon", "unknown_owned_wagon")
    if unit:
        quote = round_trip(game, permit, unit, observer)
        response["quote"] = quote
        response["unit_version"] = unit.version
        response["season_routes"] = season_routes(game, permit, unit)
        response.update(offered_freight(game, permit, unit, observer))
    return response


def visible_traffic(game: Game, faction: str, observer: bool) -> set[str] | None:
    if observer:
        return None
    visible = game.visible_nodes(faction)
    return {u.id for u in game.state.squads.values() if u.faction == faction or u.node in visible}


def offered_freight(game: Game, permit: Permit, wagon: Squad, observer: bool) -> dict:
    """Quote freight under the buyer's incoming terms, without installing the permit."""
    execute = game.state.second + 1
    if (permit.state != "offered" or permit.proposed_by == permit.buyer or execute >= permit.until
            or permit.starts and execute > permit.starts or gate_obstacle(game, permit)
            or wagon.replacement or permit.units and wagon.id not in permit.units
            or not game.economy.can_stock(permit.buyer, permit.node)
            or game.economy.stock(permit.buyer, permit.node, "wood") < permit.fee):
        return {}
    assumed = permit.model_copy(update={"state": "active", "starts": permit.starts or execute})
    scope = visible_traffic(game, permit.buyer, observer)
    if permit.delivery_order:
        return bound_delivery(game, assumed, execute, scope) if wagon.order_id == permit.delivery_order else {}
    if wagon.job:
        return committed_freight(game, assumed, wagon, execute, scope)
    if wagon.leg or wagon.dispatch:
        return {}
    return offered_claim(game, assumed, wagon, execute, scope)


def offered_claim(game: Game, permit: Permit, wagon: Squad, execute: int, scope: set[str] | None) -> dict:
    scenario, nav, market = game.scenario, game.navigation, game.market
    town, transfer = scenario.market.node, scenario.transfer_seconds
    if scenario.edges[permit.edge].other(permit.node) != town:
        return {}
    deadline = min(execute + scenario.market.order_seconds, game.season_end)
    home = scenario.factions[wagon.faction].home
    for order in game.market.open_orders():
        if market.claim_blocker(wagon.faction, order):
            continue
        load = max(0, order.food - wagon.cargo.get("grain", 0))
        if load and (game.economy.cargo_room(wagon, "grain") < load
                     or not game.economy.can_stock(wagon.faction, wagon.node)
                     or game.economy.stock(wagon.faction, wagon.node, "grain") < load):
            continue
        depart = execute + (transfer if load else 0)
        for entrance, exit_ in ((permit.edge, ""), ("", permit.edge)):
            outbound = nav.route(wagon, town, start=depart, entrance=entrance, visible_units=scope,
                                 assumed_permit=permit)
            if outbound is None or (finish := outbound.arrival + transfer) > deadline:
                continue
            returning = nav.route(wagon, home, origin=town, start=finish, departure=exit_, visible_units=scope,
                                  assumed_permit=permit)
            if returning is None:
                continue
            tolls = market.route_tolls(wagon, outbound.edges, depart, visible_units=scope, assumed_permit=permit)
            tolls.update(market.route_tolls(wagon, returning.edges, finish, origin=town, visible_units=scope,
                                           assumed_permit=permit))
            if permit.id not in tolls or sum(tolls.values()) > permit.fee:
                continue
            return {"claim_after_accept": {
                "action": "claim", "object_id": wagon.id, "parameters": {
                    "order": order.id, "route": outbound.edges, "return_node": home, "return_route": returning.edges,
                    "max_fee": permit.fee, "requires_permit": permit.id}},
                "freight": {"unit": wagon.id, "order": order.id, "origin": wagon.node, "route": outbound.edges,
                            "finish": finish, "deadline": deadline, "return_arrives": returning.arrival}}
    return {}


def delivery_wagon(game: Game, buyer: str, order_id: str, units: list[str]) -> Squad | None:
    order = game.state.orders.get(order_id)
    if order is None or order.faction != buyer or order.state != "claimed":
        return None
    wagon = game.state.squads.get(order.unit)
    if (wagon and wagon.faction == buyer and wagon.kind == "wagon" and wagon.order_id == order.id
            and (not units or wagon.id in units) and not wagon.replacement
            and wagon.job and wagon.job.kind == "delivery" and wagon.job.details["phase"] in {"load", "outbound"}
            and wagon.cargo.get("grain", 0) + wagon.job.reservation.get("grain", 0) >= order.food):
        return wagon
    return None


def bound_delivery(game: Game, permit: Permit, execute: int, scope: set[str] | None) -> dict:
    wagon = delivery_wagon(game, permit.buyer, permit.delivery_order, permit.units)
    return committed_freight(game, permit, wagon, execute, scope, current_route=True) if wagon else {}


def committed_freight(
    game: Game, permit: Permit, wagon: Squad, execute: int, scope: set[str] | None, *, current_route: bool = False,
) -> dict:
    job = wagon.job
    if (job is None or job.kind not in {"delivery", "reship"}
            or job.finish is not None and not (current_route and job.details["phase"] == "load")
            or wagon.leg and wagon.leg.blocked_since is not None):
        return {}
    nav, market, scenario = game.navigation, game.market, game.scenario
    origin = wagon.leg.destination if wagon.leg else wagon.node
    depart = max(execute, wagon.leg.arrives if wagon.leg else execute, job.finish or execute)
    # A wagon already entering town must finish unloading before taking a return route.
    if origin == job.target:
        return {}
    order = game.state.orders.get(wagon.order_id)
    delivery = job.kind == "delivery"
    deadline = order.deadline if delivery and order else None
    maximum = job.details.get("max_fee")
    remaining = job.route[1:] if wagon.leg and job.route[:1] == [wagon.leg.edge] else job.route
    attempts = [dict(explicit=remaining if job.route_locked or not current_route else None)]
    ends = scenario.edges[permit.edge].ends
    if not current_route and job.target in ends:
        attempts.append(dict(entrance=permit.edge))
    if not current_route and origin in ends:
        attempts.append(dict(departure=permit.edge))
    for index, attempt in enumerate(attempts):
        route = nav.route(wagon, job.target, origin=origin, start=depart, visible_units=scope,
                          assumed_permit=permit, **attempt)
        if route is None:
            continue
        finish = route.arrival + (scenario.transfer_seconds if delivery else 0)
        tolls = market.route_tolls(wagon, route.edges, depart, origin=origin, visible_units=scope,
                                 assumed_permit=permit)
        if (permit.id not in tolls or deadline is not None and finish > deadline
                or maximum is not None and job.details.get("fees_paid", 0) + sum(tolls.values()) > maximum):
            continue
        result = {"freight": {"unit": wagon.id, "order": wagon.order_id, "origin": origin, "target": job.target,
                              "route": route.edges, "finish": finish, "deadline": deadline}}
        if current_route or index == 0 and job.route_locked:
            return {**result, "continues_after_accept": True}
        return {**result, "reroute_after_accept": {"action": "reroute", "object_id": wagon.id,
                                                  "replaces": job.command_id, "parameters": {
                                                      "route": route.edges, "requires_permit": permit.id}}}
    return {}


def contract_records(game: Game, permit: Permit, viewer: str, observer: bool) -> dict:
    records = {}
    passage = None
    contested = 0
    for event in game.state.events:
        if event.data.get("permit") == permit.id and event.kind.startswith("agreement."):
            records[event.kind.removeprefix("agreement.")] = event.id
            if event.kind == "agreement.paid":
                crossed = game.event(event.data["passage"])
                passage = {key: crossed.data[key] for key in ("unit", "from", "to", "entered")}
                passage["exited"] = crossed.second
                if observer or viewer == permit.buyer:
                    passage["receipt"] = crossed.id
        if ("signed" in records and "breached" not in records and event.data.get("node") == permit.node
                and event.id > records["signed"] and permit.starts <= event.second < permit.starts + permit.duration):
            if event.kind == "site.contested":
                contested = event.id
                records["contested"] = event.id
                records.pop("cleared", None)
            elif contested and event.kind in {"site.cleared", "site.pressured"}:
                records["cleared"] = event.id
                contested = 0
            elif event.kind in {"site.vacant", "site.occupied", "site.flag_removed"}:
                records[event.kind.removeprefix("site.")] = event.id
    return {"receipts": records, "first_passage": passage}


def round_trip(game: Game, permit: Permit, unit: Squad, observer: bool) -> dict:
    """Quote the window on this edge for a grain run using the wagon's current location."""
    nav, spec = game.navigation, game.scenario
    now = game.state.second
    starts = permit.starts or now + 1
    ends = starts + permit.duration
    edge = spec.edges[permit.edge]
    far = edge.other(permit.node)
    scope = visible_traffic(game, unit.faction, observer)
    origin = unit.leg.destination if unit.leg else unit.node
    ready = max(now, unit.leg.arrives if unit.leg else now, (unit.job.finish or now) if unit.job else now)
    obstacle = gate_obstacle(game, permit)
    unusable = permit.state if permit.state in {"breached", "withdrawn"} else ""
    if permit.state == "offered" and permit.starts and permit.starts <= now:
        unusable = "agreement_start_elapsed"

    def crossing(source: str, arrive: int) -> dict:
        earliest = nav.lane_time(unit, permit.edge, source, arrive, scope)
        entry = max(earliest, starts)
        if permit.units and unit.id not in permit.units:
            reason = "beneficiary_excluded"
        elif permit.direction_from and permit.direction_from != source:
            reason = "direction_excluded"
        else:
            reason = unusable or ("permit_window_ends" if entry >= ends else obstacle)
        return {"from": source, "earliest": earliest, "enters": entry, "covered": not reason, "reason": reason}

    quote = {"unit": unit.id, "starts": starts, "ends": ends, "outbound": None, "return": None, "reason": ""}
    if unit.leg and unit.leg.blocked_since is not None:
        return {**quote, "reason": "road_unbuilt_or_blocked"}
    if origin == far:
        if unit.job and unit.job.kind == "delivery" and unit.job.target == far and unit.job.details["phase"] == "outbound":
            ready += spec.transfer_seconds
        return {**quote, "return": crossing(far, ready)}
    loaded = unit.cargo.get("grain", 0)
    if unit.job and unit.job.finish is not None and unit.job.kind in {"load", "delivery", "haul", "reship"}:
        loaded += unit.job.reservation.get("grain", 0)
    if loaded < spec.market.food_per_order:
        ready += spec.transfer_seconds
    approach = nav.route(unit, permit.node, origin=origin, start=ready, visible_units=scope)
    if approach is None:
        return {**quote, "reason": "no_route_to_gate"}
    outward = crossing(permit.node, approach.arrival)
    town = outward["enters"] + edge.seconds + spec.transfer_seconds
    return {**quote, "outbound": outward, "return": crossing(far, town)}


def season_routes(game: Game, permit: Permit, unit: Squad) -> list[dict]:
    """Project the season-end departure on proven routes using today's policy and signed terms."""
    home = game.scenario.factions[unit.faction].home
    paths: dict[tuple[str, ...], int | None] = {}
    window = game.season_end - game.scenario.stable_route_seconds
    for order in game.state.orders.values():
        if order.faction != unit.faction or order.season != game.state.season or order.state != "delivered":
            continue
        if order.delivered is None or order.delivered > window:
            continue
        routes = [(route.edges, route.open_since) for route in order.operating_routes] or [
            (order.route, order.open_since)
        ]
        for edges, open_since in routes:
            if permit.edge in edges:
                key = tuple(edges)
                previous = paths.get(key)
                if key not in paths or open_since is not None and (previous is None or open_since < previous):
                    paths[key] = open_since

    result = []
    for edges, since in paths.items():
        first_leg = edges[:edges.index(permit.edge)]
        entry = game.season_end + sum(game.scenario.edges[edge].seconds for edge in first_leg)
        path = list(edges)
        stays_open = since is not None and since <= window if game.state.second >= window else True
        interrupted = next((
            second for second in range(max(game.state.second, window), game.season_end + 1)
            if not game.market.route_operates(unit, home, path, at=second)
        ), None) if stays_open else None
        result.append({
            "route": path, "open_since": since, "window_began": window,
            "earliest_entry": entry, "continues_through_review": stays_open and interrupted is None,
            "projected_interruption": interrupted,
            "can_depart": game.market.route_operates(unit, home, path, at=game.season_end),
        })
    return result
