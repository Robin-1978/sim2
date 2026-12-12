"""Project actionable freight commitments from the commander's authorized view."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .rules import CAMP_GRAIN_TARGET, MAX_FREIGHT_FEE

if TYPE_CHECKING:
    from ...platform.rts.service import Session


FREIGHT_JOBS = {"delivery", "reship"}
ROAD_BLOCKS = {"gate_contested", "permit_required", "permit_budget", "road_unbuilt_or_blocked", "no_route"}


def open_orders(view: dict) -> list[dict]:
    faction, now = view["faction"], view["world_second"]
    if now < view["control"][faction]["order_cooldown"]:
        return []
    orders = [order for order in view["orders"].values() if order["season"] == view["season"]]
    if any(order["state"] == "claimed" and order["faction"] == faction for order in orders):
        return []
    return [order for order in orders if order["state"] == "open"
            and (order["exclusive_until"] <= now or order["exclusive_for"] == faction)]


def ready_to_claim(unit: dict, view: dict, food: int) -> bool:
    if unit["leg"] or unit["job"] or unit["replacement"] or unit["dispatch"] or unit["cargo"].get("wood"):
        return False
    node = unit["node"]
    in_stock = view["stocks"][node].get("grain", 0) if view["nodes"][node]["stock_available"] else 0
    return in_stock + unit["cargo"].get("grain", 0) >= food


def claimable_wagons(view: dict, orders: list[dict]) -> set[str]:
    if not orders:
        return set()
    food = min(order["food"] for order in orders)
    return {unit["id"] for unit in view["units"].values()
            if unit["faction"] == view["faction"] and unit["kind"] == "wagon" and ready_to_claim(unit, view, food)}


def freight_window_opened(view: dict, previous: int) -> bool:
    """A cooldown or exclusive invitation can end without an event at that second."""
    orders = open_orders(view)
    if not claimable_wagons(view, orders):
        return False
    faction = view["faction"]
    cooldown = view["control"][faction]["order_cooldown"]
    return any(previous < max(cooldown, order["exclusive_until"] if order["exclusive_for"] != faction else 0)
               <= view["world_second"] for order in orders)


def freight_wake(view: dict) -> set[int]:
    """Notice when a free vehicle can use a newly available order."""
    orders = open_orders(view)
    wagons = claimable_wagons(view, orders)
    if not wagons:
        return set()
    open_ids = {order["id"] for order in orders}
    signals = set()
    for event in view["events"]:
        kind, data = event["kind"], event["data"]
        if (kind == "order.published" and data["order"] in open_ids
                or kind == "command.rejected" and data.get("object") in wagons and data.get("action") == "claim"
                and data.get("reason") in {"order_not_open", "stale_unit_version", "invitation_only"}
                or kind == "cargo.turnaround" and data.get("unit") in wagons
                or kind == "job.completed" and data.get("unit") in wagons
                and data.get("kind") in {"load", "unload", "haul"}):
            signals.add(event["id"])
    return signals


def route_work(unit: dict) -> dict:
    job = unit["job"]
    if not job or unit["replacement"] or job["kind"] not in FREIGHT_JOBS or job["finish"] is not None:
        return {}
    return job


def committed_edges(unit: dict) -> list[str] | None:
    job, leg = unit["job"], unit["leg"]
    if not job["route_locked"]:
        return None
    route = job["route"]
    return route[1:] if leg and route[:1] == [leg["edge"]] else route


def valid_freight_route(quote: dict, job: dict) -> bool:
    if not quote["reachable"]:
        return False
    if job["kind"] == "delivery" and quote["finish"] > quote["deadline"]:
        return False
    maximum = job["details"].get("max_fee")
    return maximum is None or job["details"].get("fees_paid", 0) + quote["fee_wood"] <= maximum


def freight_commitment(session: Session, view: dict, unit: dict, job: dict, route: list[str] | None) -> dict:
    delivery = job["kind"] == "delivery"
    quote = session.forecast(view["faction"], unit["id"], job["target"],
                             route=route, delivery=delivery, return_node="")
    order = view["orders"].get(unit["order_id"], {})
    return {
        "order": unit["order_id"],
        "route": quote["route"],
        "locked": route is not None,
        "finish": quote.get("finish"),
        "deadline": order.get("deadline"),
        "fee_wood": quote.get("fee_wood"),
        "usable": valid_freight_route(quote, job),
        "reason": quote.get("reason", ""),
    }


def route_options(session: Session, view: dict, unit: dict, job: dict) -> list[dict]:
    faction = view["faction"]
    quotes = [session.forecast(faction, unit["id"], job["target"], delivery=job["kind"] == "delivery",
                               return_node="")]
    if not valid_freight_route(quotes[0], job):
        quotes.extend(session.forecast(faction, unit["id"], job["target"], delivery=job["kind"] == "delivery",
                                       return_node="", entrance=edge)
                      for edge, road in view["edges"].items() if job["target"] in road["ends"])
    return sorted((quote for quote in quotes if valid_freight_route(quote, job)), key=lambda quote: quote["finish"])


def committed_grain(view: dict, own: list[dict], site: str) -> int:
    """Count grain already carried, reserved for delivery, or locked in a local exchange."""
    incoming = 0
    for unit in own:
        job = unit["job"]
        if (not job or unit["replacement"] or unit["blocked_reason"] not in {"", "busy"}
                or (unit["leg"] or {}).get("blocked_since") is not None):
            continue
        details = job["details"]
        if details.get("resource") != "grain":
            continue
        if (job["kind"] == "haul" and job["target"] == site and details["phase"] != "return"
                and not details.get("recipient")):
            goods = job["reservation"] if details["phase"] == "pickup" else unit["cargo"]
            funded = goods.get("grain", 0)
            incoming += min(funded, details["amount"])
        elif job["kind"] == "unload" and unit["node"] == site and job["finish"] is not None:
            incoming += min(unit["cargo"].get("grain", 0), details["amount"])
    for exchange in view["exchanges"].values():
        if exchange["node"] == site and exchange["state"] == "locked":
            goods = exchange["take"] if exchange["proposer"] == view["faction"] else exchange["give"]
            incoming += goods.get("grain", 0)
    return incoming


def stalled_grain_pickup(unit: dict, job: dict, view: dict, own: list[dict]) -> dict:
    details = job["details"]
    if (job["kind"] != "haul" or details["resource"] != "grain" or details["phase"] != "pickup"
            or job["finish"] is not None or unit["blocked_reason"] != "awaiting_stock"):
        return {}
    source = details["source"]
    grain = view["stocks"][source].get("grain", 0)
    inbound = committed_grain(view, own, source)
    if grain + inbound >= details["amount"]:
        return {}
    return {"unit": unit["id"], "command_id": job["command_id"], "source": source,
            "grain": grain, "incoming_grain": inbound, "required": details["amount"],
            "waiting_since": unit["blocked_since"]}


def waiting_home_loads(own: list[dict], home: str) -> dict:
    waiting = {}
    for unit in own:
        loading = unit.get("dispatch_loading")
        if not loading or loading["source"] != home or not loading["source_available"] or not loading["shortfall"]:
            continue
        waiting[unit["id"]] = {key: loading[key] for key in (
            "load_grain", "reserve_grain", "warehouse_required", "shortfall",
        )}
    return waiting


def estimate_loading_stock(session: Session, waiting: dict, first_batch: int | None,
                           *, repeat: bool, stock_target: int) -> None:
    if first_batch is None:
        return
    scenario = session.scenario
    for load in waiting.values():
        batches = (load["shortfall"] + scenario.grain_yield - 1) // scenario.grain_yield
        if (repeat or batches == 1) and (not stock_target or stock_target >= load["warehouse_required"]):
            load["stock_ready_if_production_continues"] = first_batch + (batches - 1) * (scenario.production_time("grain") + 1)


def camp_supply(session: Session, view: dict) -> dict:
    faction = view["faction"]
    home = view["factions"][faction]["home"]
    food = session.scenario.market.food_per_order
    grain = view["stocks"][home].get("grain", 0)
    if not view["nodes"][home]["stock_available"]:
        return {}
    own = [unit for unit in view["units"].values() if unit["faction"] == faction]
    waiting = waiting_home_loads(own, home)
    if grain >= 2 * food and not waiting:
        return {}
    result = {"site": home, "grain": grain, "grain_per_load": food}
    if waiting:
        result["waiting_dispatches"] = waiting
    eligible = []
    for unit in own:
        if unit["kind"] != "worker" or unit["replacement"]:
            continue
        job = unit["job"]
        if job and job["kind"] == "collect" and job["target"] == home and job["details"]["resource"] == "grain":
            estimate_loading_stock(session, waiting, job["finish"], repeat=job["details"]["repeat"],
                                   stock_target=job["details"]["until_stock"])
            return {**result, "producer": unit["id"], "next_grain": job["finish"]}
        if unit["leg"]:
            continue
        stalled = {}
        if job and job["kind"] != "collect":
            stalled = stalled_grain_pickup(unit, job, view, own)
            if not stalled:
                continue
        quote = session.forecast(faction, unit["id"], home, return_node="")
        if quote["reachable"]:
            remaining = unit["work_memory"].get(f"{home}:grain", session.scenario.production_time("grain"))
            eligible.append((bool(stalled), quote["arrives"] + 1 + remaining, unit["id"], stalled))
    if eligible:
        _, finish, worker, stalled = min(eligible, key=lambda option: option[:3])
        dispatch_target = max((load["warehouse_required"] for load in waiting.values()), default=0)
        target = max(CAMP_GRAIN_TARGET, dispatch_target)
        estimate_loading_stock(session, waiting, finish, repeat=True, stock_target=target)
        result["first_grain_estimate"] = finish
        result["draft"] = {"action": "collect", "object_id": worker, "parameters": {
            "target": home, "resource": "grain", "repeat": True, "until_stock": target}}
        if stalled:
            result["stalled_haul"] = stalled
            result["draft"]["replaces"] = stalled["command_id"]
    return result


def standing_freight(session: Session, view: dict, unit: dict, home: str, town: str) -> dict:
    job = unit["job"]
    stalled_sale = (job and job["kind"] == "haul" and job["target"] == town and job["finish"] is None
                    and job["details"]["resource"] == "grain" and unit["blocked_reason"] == "awaiting_stock")
    if unit["leg"] or unit["replacement"] or job and not stalled_sale:
        return {}
    dispatch = unit["dispatch"]
    if dispatch and (dispatch["source"] != home or dispatch["return_node"] != home):
        return {}
    faction = view["faction"]
    food = session.scenario.market.food_per_order
    short = view["stocks"][home].get("grain", 0) < food
    reserve = dispatch.get("min_grain", food)
    budget = dispatch.get("max_fee", MAX_FREIGHT_FEE)
    parameters = {"source": home, "return_node": home, "preload": True, "min_grain": reserve, "max_fee": budget}
    draft = {"action": "dispatch", "object_id": unit["id"], "parameters": parameters}
    if job:
        draft["replaces"] = job["command_id"]
    ordinary = session.forecast(faction, unit["id"], town, return_node=home, dispatch=True,
                                min_grain=reserve, max_fee=budget)
    options = {}
    if not dispatch and (short or stalled_sale or unit["node"] != home or unit["cargo"].get("wood")):
        if ordinary["configurable"]:
            if not job:
                options["home_circuit"] = parameters
            options["stage_home_circuit"] = draft
            if ordinary["reason"]:
                options["circuit_wait"] = ordinary["reason"]
    roads = view["edges"]
    entrances = {edge: project["state"] for project in view["projects"].values()
                 if project["state"] in {"open", "adopted"} and project["survey_node"]
                 for edge in project["built_edges"]
                 if town in roads[edge]["ends"] and roads[edge]["open"] and not roads[edge]["gate"]}
    for edge, state in sorted(entrances.items()):
        quote = session.forecast(faction, unit["id"], town, return_node=home, dispatch=True,
                                 entrance=edge, return_exit=edge, min_grain=reserve, max_fee=budget)
        if (quote["reachable"] and quote["finish"] <= quote["deadline"]
                and max(quote["fee_wood"], quote["setup_fee_wood"]) <= budget
                and (dispatch.get("route"), dispatch.get("return_route")) !=
                (quote["route"], quote["return_route"])):
            load = quote["load_grain"]
            shortfall = max(0, load + reserve - quote["source_grain"]) if load else 0
            key = "new_road_circuit" if state == "open" else "public_road_circuit"
            options[key] = {"edge": edge, "stock_needed": shortfall, "finish": quote["finish"],
                            "return_arrives": quote["return_arrives"], "fee_wood": quote["fee_wood"],
                            "fastest_finish": ordinary["finish"], "fastest_return": ordinary["return_arrives"],
                            "draft": {**draft, "parameters": {**parameters, "route": quote["route"],
                                                              "return_route": quote["return_route"]}}}
    return options


def forward_circuit(session: Session, view: dict, unit: dict, town: str) -> dict:
    if unit["leg"] or unit["job"] or unit["replacement"]:
        return {}
    faction = view["faction"]
    food = session.scenario.market.food_per_order
    current = unit["dispatch"]
    quotes = []
    for site, node in view["nodes"].items():
        stock = view["stocks"][site].get("grain", 0)
        if (node["outpost"] != faction or not node["stock_available"] or stock < food
                or current.get("source") == site):
            continue
        reserve = min(food, stock - food)
        maximum = current.get("max_fee", MAX_FREIGHT_FEE)
        quote = session.forecast(faction, unit["id"], town, dispatch=True, return_node=site,
                                 min_grain=reserve, max_fee=maximum)
        if not quote["configurable"] or quote["reason"]:
            continue
        draft = {"action": "dispatch", "object_id": unit["id"], "parameters": {
            "source": site, "return_node": site, "preload": True, "min_grain": reserve, "max_fee": maximum,
            "route": quote["route"], "return_route": quote["return_route"],
        }}
        quotes.append({"source": site, "source_grain": stock, "kept_grain": reserve,
                       "setup_route": quote["setup_route"], "finish": quote["finish"],
                       "return_arrives": quote["return_arrives"], "fee_wood": quote["fee_wood"], "draft": draft})
    return min(quotes, key=lambda quote: (quote["finish"], quote["return_arrives"], quote["source"]), default={})


def freight_choices(session: Session, view: dict, forecasts: dict[str, dict],
                    unused_entrances: set[str]) -> dict[str, dict]:
    faction = view["faction"]
    home = view["factions"][faction]["home"]
    orders = open_orders(view)
    town = view["market"]["node"]
    choices = {}
    for id_, quote in forecasts.items():
        unit = view["units"][id_]
        options = {}
        if action := unit.get("hold_action"):
            previous = unit["replacement"] or unit["job"] or {}
            options[action] = {"draft": {"action": action, "object_id": id_,
                                         "replaces": previous.get("command_id", ""), "parameters": {}}}
        if job := route_work(unit):
            remaining = committed_edges(unit)
            commitment = freight_commitment(session, view, unit, job, remaining)
            options["current_commitment"] = commitment
            if not commitment["usable"] or unit["blocked_reason"] in ROAD_BLOCKS:
                routes = route_options(session, view, unit, job)
                if routes and routes[0]["route"] != commitment["route"]:
                    reroute = routes[0]
                    options["reroute"] = {"target": job["target"], "route": reroute["route"],
                                          "finish": reroute["finish"], "deadline": reroute["deadline"],
                                          "fee_wood": reroute["fee_wood"],
                                          "draft": {"action": "reroute", "object_id": id_,
                                                    "parameters": {"route": list(reroute["route"])}}}
        if (quote["reachable"] and quote["finish"] <= quote["deadline"]
                and (claimable := [order["id"] for order in orders if ready_to_claim(unit, view, order["food"])])):
            returning = quote["return_route"] if quote["return_arrives"] is not None else None
            options["claim"] = {"orders": claimable, "route": quote["route"], "finish": quote["finish"],
                                "deadline": quote["deadline"], "return_arrives": quote["return_arrives"],
                                "fee_wood": quote["fee_wood"],
                                "draft": {"action": "claim", "object_id": id_, "parameters": {
                                    "order": claimable[0], "route": quote["route"],
                                    "return_node": home if returning is not None else "",
                                    "return_route": returning, "max_fee": max(MAX_FREIGHT_FEE, quote["fee_wood"]),
                                }}}
            entrances = {}
            bounty = view["market"].get("diversion", {})
            bounty_entrances = set(bounty["alternatives"]) if bounty.get("state") == "open" else set()
            for edge in sorted(unused_entrances | bounty_entrances):
                road = view["edges"][edge]
                if town not in road["ends"] or not road["open"]:
                    continue
                alternative = session.forecast(faction, id_, town, delivery=True, entrance=edge,
                                               return_node=home, return_exit=edge)
                if alternative["reachable"] and (alternative["return_arrives"] is None
                                                  or alternative["fee_wood"] > MAX_FREIGHT_FEE):
                    alternative = session.forecast(faction, id_, town, delivery=True, entrance=edge, return_node=home)
                if (alternative["reachable"] and alternative["finish"] <= alternative["deadline"]
                        and alternative["return_arrives"] is not None and alternative["fee_wood"] <= MAX_FREIGHT_FEE):
                    entrances[edge] = {
                        "finish": alternative["finish"], "deadline": alternative["deadline"],
                        "return_arrives": alternative["return_arrives"], "fee_wood": alternative["fee_wood"],
                        "draft": {"action": "claim", "object_id": id_, "parameters": {
                            "order": claimable[0], "route": alternative["route"], "return_node": home,
                            "return_route": alternative["return_route"], "max_fee": MAX_FREIGHT_FEE}},
                    }
            new_entrances = {edge: quote for edge, quote in entrances.items() if edge in unused_entrances}
            if new_entrances:
                options["unused_entrances"] = new_entrances
            bounty_quotes = {edge: quote for edge, quote in entrances.items() if edge in bounty_entrances}
            if bounty_quotes:
                options["diversion_quotes"] = bounty_quotes
        if unit["node"] != home and unit["cargo"].get("grain", 0) >= session.scenario.market.food_per_order and (
                not unit["leg"] and not unit["job"] and not unit["replacement"] and not unit["dispatch"]):
            interval = session.scenario.market.demand_seconds
            now = view["world_second"]
            options["loaded_at_waypoint"] = {
                "site": unit["node"], "grain": unit["cargo"]["grain"], "open_orders": [order["id"] for order in orders],
                "claim_not_before": max(now, view["control"][faction]["order_cooldown"]),
                "next_market_review": min(view["season_end"], now + interval - (now - view["season_began"]) % interval),
            }
        options.update(standing_freight(session, view, unit, home, town))
        if forward := forward_circuit(session, view, unit, town):
            options["forward_circuit"] = forward
        if options:
            choices[id_] = options
    return choices
