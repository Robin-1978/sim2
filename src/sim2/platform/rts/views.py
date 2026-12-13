"""Authorized projections for both a desktop commander and faction Agents."""

from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from typing import TYPE_CHECKING

from .camp import worker_orders
from .economy import RATION_WARNING_SECONDS
from .gate_views import gate_logistics
from .haul_quotes import guard_relief_quotes, missed_relief_return, shipment_quotes
from .opportunities import command_opportunities
from .reports import present_report
from .rights import permit_status
from .state import MAX_PERMIT_FEE, ROUTABLE_JOBS, Event, Squad, require

if TYPE_CHECKING:
    from .engine import Game


def public_unit(unit: Squad, observed: int) -> dict:
    return {
        "id": unit.id, "faction": unit.faction, "kind": unit.kind, "node": unit.node,
        "leg": unit.leg.model_dump(exclude={"permit", "shared_with", "shared_from"}) if unit.leg else None,
        "stance": unit.stance, "observed": observed,
    }


def project_road_effect(game: Game, key: str) -> dict:
    roads = game.scenario.edges
    return {"opens": [edge for edge, spec in roads.items() if spec.project == key],
            "widens": [edge for edge, spec in roads.items() if spec.widen == key]}


def visible_receipts(events: list[Event], viewer: str | None) -> list[int]:
    return [event.id for event in events if viewer is None or not event.audience or viewer in event.audience]


def project_event_details(game: Game, kind: str, data: dict, viewer: str | None) -> None:
    if kind == "project.issue":
        data["evidence"] = visible_receipts([game.event(receipt) for receipt in data.get("evidence", [])], viewer)
    elif kind == "project.opened":
        data["road_effect"] = project_road_effect(game, data["project"])
    elif kind == "project.adopted":
        passages = [game.event(receipt) for receipt in data["passages"]]
        data["path"] = [passage.data["edge"] for passage in passages]
        data["passages"] = visible_receipts(passages, viewer)


def command_source(game: Game, data: dict) -> str:
    source = data.get("source", "")
    # Historical rule supplements used the agent's authority and the rule command ID.
    pieces = str(data.get("command", "")).split(":")
    if (source == "agent" and len(pieces) == 4 and pieces[0] == "rules"
            and all(piece.isdecimal() for piece in pieces[1:]) and int(pieces[1]) == data.get("epoch")):
        from_plan = any(event.kind == "model.plan" and event.data["faction"] == data.get("faction")
                        and data["command"] in event.data["commands"] for event in game.state.events)
        if not from_plan:
            return "rules_fallback"
    return source


def season_time(record: dict, season: int, game: Game) -> None:
    record.update(time_scope="season", season=season, second=(season - 1) * game.scenario.season_seconds)


def honor_reasons(book: dict) -> dict:
    scores = book["works_result"]["scores"].values()
    eligible = any(row["qualified"] for row in book["standings"].values())
    return {"commerce": "awarded" if book["winner"] else "tied_rank" if eligible else "no_qualified_side",
            "defense": "awarded" if book["honors"]["defense"] else "no_qualified_holder",
            "works": "awarded" if book["honors"]["works"] else "tied_rank" if max(scores, default=0)
            else "needs_two_beneficiaries"}


def honor_evidence(game: Game, event: Event, viewer: str | None) -> list[int]:
    track, winner = event.data["track"], event.data["faction"]
    sources = list(event.data["sources"])
    if track == "works":
        book = next((row for row in game.state.books if row["season"] == event.season), None)
        if book:
            sources = game.works.honor_sources(book)
    elif track == "commerce" and winner:
        sources.extend(a.receipt for a in game.state.assurances.values()
                       if a.season == event.season and a.sponsor == winner and a.state == "fulfilled")
    return visible_receipts([game.event(receipt) for receipt in sorted(set(sources))], viewer)


def event_view(game: Game, event: Event, faction: str, *, observer: bool, include_audience: bool = False) -> dict:
    view = event.model_dump() if include_audience else event.model_dump(exclude={"audience"})
    viewer = None if observer else faction
    data = view["data"]
    if event.kind == "works.benefit" and not observer and faction != data["beneficiary"]:
        season_time(view, event.season, game)
    if event.kind == "season.closed" and "honors" in data:
        data["honor_reasons"] = honor_reasons(data)
    if event.kind == "defense.qualified" and (observer or data["faction"] == faction) and event.id > 1:
        proof = game.event(event.id - 1)
        if proof.kind == "defense.supply_proven" and proof.data["faction"] == data["faction"]:
            data["evidence"] = [proof.id]
    if event.kind == "defense.supply_proven":
        data["evidence"] = [data["meal"], *data["arrivals"]]
    if event.kind == "valley.honor":
        data["evidence"] = honor_evidence(game, event, viewer)
    if event.kind in {"command.accepted", "command.rejected"}:
        data["source"] = command_source(game, data)
    if event.kind == "story.recorded":
        if (data["event"] == "works.benefit" and not observer and faction != data["subject"]["beneficiary"]):
            season = data["subject"]["season"]
            season_time(data, season, game)
            season_time(view, season, game)
        project_event_details(game, data["event"], data["subject"], viewer)
        present_report(game, data)
    else:
        project_event_details(game, event.kind, data, viewer)
    if event.kind == "assurance.refunded" and data["reason"] in {"expired", "cancelled"}:
        for receipt in range(event.id - 1, 0, -1):
            closing = game.event(receipt)
            if closing.second != event.second:
                break
            if closing.kind == "order." + data["reason"] and closing.data["order"] == data["order"]:
                data["closure"] = receipt
                break
    return view


def project_view(game: Game, key: str, viewer: str | None, visible_units: set[str] | None) -> dict:
    spec, project = game.scenario.projects[key], game.state.projects[key]
    data = {
        **project.model_dump(), "name": spec.name, "site": spec.site,
        "wood": spec.wood, "work_seconds": spec.work_seconds, "survey_node": spec.survey_node,
        "built_edges": [edge for edge, road in game.scenario.edges.items() if road.project == key or road.widen == key],
        "road_effect": project_road_effect(game, key),
        "evidence": visible_receipts([game.event(receipt) for receipt in project.evidence], viewer),
    }
    if project.issue_receipt:
        data["issue_edge"] = game.event(project.issue_receipt).data["edge"]
    crew = game.projects.active_crew(key) if project.state == "building" else None
    data["construction_active"] = crew is not None
    if game.scenario.valley:
        labor = game.works.state.get("joint_labor", {}).get(key, {})
        pledged = sorted({u.faction for u in game.projects.joint_teams(key)})
        data["joint"] = {"pledged": pledged, "labor": dict(labor)}
        if (viewer and viewer not in pledged and project.state in {"approved", "building"}
                and (not spec.survey_node or project.surveyed) and (not crew or crew.job.details.get("joint"))
                and not game.state.sites[spec.site].contested):
            candidates = []
            for u in game.state.squads.values():
                if (u.faction != viewer or u.kind != "worker" or u.leg or u.replacement or u.cargo
                        or u.job and u.job.kind != "collect"):
                    continue
                route = game.navigation.route(u, spec.site, start=game.state.second + 1, visible_units=visible_units)
                if route and (not crew or route.arrival + 10 <= crew.job.finish):
                    candidates.append((route.arrival, u.id, route.edges))
            if candidates:
                arrival, worker, route = min(candidates)
                data["joint"].update(arrival=arrival, worker=worker, route=route)
    if game.projects.accepting_pressure(key):
        data["pressure"] = {
            "trigger": spec.trigger, "edge": spec.trigger_edge, "required": spec.required_evidence,
            "window": spec.evidence_window, "wait": spec.wait_seconds,
            "groups": [{
                "edge": group[0].data["edge"],
                "expired": bool(group[0].data.get("expired_receipt")),
                "receipts": [event.id for event in group],
            } for group in game.projects.pressure_groups(key, viewer)],
        }
    elif viewer and project.state in {"approved", "building"}:
        data["funding"] = project_funding(game, key, viewer, visible_units)
    return data


def project_funding(game: Game, key: str, faction: str, visible_units: set[str] | None) -> dict:
    state, eco = game.state, game.economy
    spec, project = game.scenario.projects[key], state.projects[key]
    units = [unit for unit in state.squads.values() if unit.faction == faction]
    needed = game.projects.wood_needed(key)
    accessible = eco.can_stock(faction, spec.site)
    local = min(needed, eco.stock(faction, spec.site, "wood")) if accessible else 0
    shipments = [{"unit": unit.id, "wood": unit.job.details["amount"],
                  "phase": unit.job.details["phase"], "will_build": unit.job.details["build_after_funding"]}
                 for unit in units if unit.job and not unit.replacement and unit.job.kind == "haul"
                 and unit.job.details.get("project") == key and unit.job.details["phase"] != "return"]
    deliveries: dict[str, dict] = {}
    work = project_work_quotes(game, key, units, visible_units, can_build=needed <= local)
    view = {"wood_needed": needed, "available_local_wood": local, "shipments": shipments,
            "deliveries": deliveries, "work": work}
    demand = needed - local - sum(shipment["wood"] for shipment in shipments)
    if demand <= 0 or not accessible:
        return view
    for unit, quote in shipment_quotes(game, units, spec.site, "wood", demand, visible_units).items():
        deliveries[unit] = {"source": quote["source"], "wood": quote["amount"],
                            "already_loaded": quote["already_loaded"], "seconds_to_contribute": quote["seconds"],
                            "supply_route": quote["pickup_route"], "project_route": quote["delivery_route"],
                            "can_build": state.squads[unit].kind == "worker" and (
                                not spec.survey_node or project.surveyed)}
    return view


def project_work_quotes(game: Game, key: str, units: list[Squad], visible_units: set[str] | None,
                        *, can_build: bool) -> dict[str, dict]:
    spec, project = game.scenario.projects[key], game.state.projects[key]
    surveying = bool(spec.survey_node and not project.surveyed)
    action = "survey" if surveying else "build"
    target = spec.survey_node if surveying else spec.site
    if game.projects.active_crew(key) or not surveying and not can_build or any(
            unit.job and not unit.replacement and unit.job.details.get("project") == key
            and (unit.job.kind == action or unit.job.details.get("build_after_funding")) for unit in units):
        return {}
    if game.state.sites[target].contested:
        return {}
    now, nav = game.state.second, game.navigation
    proposals = {}
    for unit in units:
        if unit.kind != "worker" or unit.leg or unit.replacement or unit.job and unit.job.kind != "collect":
            continue
        route = nav.route(unit, target, start=now + 1, survey=surveying, visible_units=visible_units)
        if route is None:
            continue
        seconds = spec.survey_seconds if surveying else spec.work_seconds - project.progress
        finish = route.arrival + seconds
        proposal = {"action": action, "target": target, "route": route.edges, "arrival": route.arrival, "finish": finish}
        if surveying:
            returning = nav.route(unit, spec.site, origin=target, start=finish, survey=True, visible_units=visible_units)
            if returning is None:
                continue
            proposal["return_to_site"] = returning.arrival
        proposals[unit.id] = proposal
    return proposals


def guard_shortages(game: Game, guards: list[Squad]) -> dict[str, int]:
    """Forecast from confirmed rations and current positions, using the settlement order for each shared depot."""
    interval = game.scenario.ration_seconds
    order = {guard.id: index for index, guard in enumerate(guards)}
    due: dict[str, int] = {}
    depots: dict[tuple[str, str], list[str]] = defaultdict(list)
    for guard in guards:
        if guard.next_ration is None:
            continue
        due[guard.id] = max(guard.next_ration, game.state.second + 1) + guard.cargo.get("grain", 0) * interval
        if game.economy.local_rations(guard):
            depots[guard.faction, guard.node].append(guard.id)
    for (faction, node), ids in depots.items():
        for _ in range(game.economy.stock(faction, node, "grain")):
            first = min(ids, key=lambda id_: (due[id_], order[id_]))
            due[first] += interval
    return due


def supply_forecast(game: Game, unit: Squad, shortage: int | None, visible_units: set[str] | None) -> dict:
    halted = unit.leg is not None and unit.leg.blocked_since is not None
    depot, route = ("", None) if halted else game.navigation.refuge_route(
        unit, require_stock=True, visible_units=visible_units)
    return {
        "shortage_at": unit.next_ration if unit.hungry else shortage,
        "warning": unit.hungry or shortage is not None and shortage - game.state.second <= RATION_WARNING_SECONDS,
        "local_grain": game.economy.local_rations(unit),
        "refuge": depot,
        "refuge_seconds": max(0, route.arrival - game.state.second) if route is not None else None,
        "blocked_edge": unit.leg.edge if halted else unit.blocked_edge,
    }


def season_handoff(game: Game, faction: str, observer: bool) -> dict:
    state = game.state
    if not state.intermission and not (state.season > 1 and state.paused and state.second == state.began):
        return {}
    outgoing = state.season if state.intermission else state.season - 1
    handoff: dict = {
        "season": outgoing, "expired_orders": [], "review": 0,
        "completed_projects": [key for key, project in state.projects.items()
                               if project.built_receipt and game.event(project.built_receipt).season == outgoing],
    }
    for event in reversed(state.events):
        if event.second < state.second:
            break
        if event.season != outgoing:
            continue
        if event.kind == "season.closed":
            handoff["review"] = event.id
        elif event.kind == "order.expired" and event.data["faction"] and (
                observer or faction == event.data["faction"]):
            handoff["expired_orders"].append({"order": event.data["order"], "receipt": event.id})
    return handoff


def campaign_progress(game: Game, faction: str) -> dict:
    state, scenario = game.state, game.scenario
    if scenario.valley:
        edition = game.valley.edition
        books = [book for book in state.books if book.get("edition") == edition]
        row = game.valley.standings()[faction]
        return {"titles": row["seasons"], "titles_needed": scenario.titles_to_win,
                "used_entrances": sorted({edge for book in books for edge in book["standings"][faction]["entrances"]}),
                "entrances_needed": 0, "last_season": edition * scenario.campaign_seasons,
                "won": any(faction in book["campaign"] for book in books)}
    books = [book for book in state.books if book["season"] <= scenario.campaign_seasons]
    entrances = {edge for book in books for edge in book["standings"][faction]["entrances"]}
    if state.season <= scenario.campaign_seasons and not state.intermission:
        entrances.update(game.market.delivery_entrances(
            order for order in state.orders.values() if order.season == state.season
            and order.state == "delivered" and order.faction == faction))
    return {"titles": sum(book["winner"] == faction for book in books), "titles_needed": scenario.titles_to_win,
            "used_entrances": sorted(entrances), "entrances_needed": scenario.distinct_exits_to_win,
            "last_season": scenario.campaign_seasons, "won": any(faction in book["campaign"] for book in books)}


def convoy_quotes(game: Game, faction: str) -> list[dict]:
    """Quote a finite freight trip with a co-located, presently available guard."""
    town = game.scenario.market.node
    entrances = [edge for edge in game.navigation.adjacent[town]
                 if game.scenario.edges[edge].wagon_escort and game.navigation.physical(edge)]
    if not entrances:
        return []
    orders = [order for order in game.state.orders.values() if not game.market.claim_blocker(faction, order)]
    if not orders:
        return []
    idle = [unit for unit in game.state.squads.values() if unit.faction == faction
            and not (unit.job or unit.leg or unit.replacement or unit.escort or unit.dispatch)]
    attached = {unit.escort for unit in game.state.squads.values() if unit.escort}
    quotes = []
    for wagon in idle:
        if wagon.kind != "wagon" or wagon.id in attached:
            continue
        guard = next((unit for unit in idle if unit.kind == "guard" and unit.node == wagon.node
                      and unit.stance == "idle" and not unit.hungry), None)
        if guard is None:
            continue
        for order in orders:
            ordinary = preview(game, faction, wagon.id, town, delivery=True, order_id=order.id)
            for edge in entrances:
                quote = preview(game, faction, wagon.id, town, delivery=True, order_id=order.id,
                                entrance=edge, with_escort=True)
                if not quote["reachable"] or quote["finish"] > quote["deadline"] or quote["return_arrives"] is None:
                    continue
                claim = {"order": order.id, "route": quote["route"], "return_node": quote["return_node"],
                         "return_route": quote["return_route"], "max_fee": quote["fee_wood"],
                         "escort": guard.id, "escort_version": guard.version}
                quotes.append({
                    "order": order.id, "edge": edge, "wagon": wagon.id, "guard": guard.id,
                    "finish": quote["finish"], "return_arrives": quote["return_arrives"],
                    "deadline": quote["deadline"], "seconds": quote["finish"] - quote["second"],
                    "fee_wood": quote["fee_wood"], "ordinary_finish": ordinary.get("finish"),
                    "draft": {"action": "claim", "object_id": wagon.id, "if_version": wagon.version, "parameters": claim},
                })
    return quotes


def freight_rescue(game: Game, faction: str, units: dict[str, dict]) -> dict[str, dict]:
    """Compare retaining the load, diverting it and returning with it at a blocked node."""
    state, spec = game.state, game.scenario
    home, town = spec.factions[faction].home, spec.market.node
    visible = set(units)
    result = {}
    for wagon in state.squads.values():
        if (wagon.faction != faction or wagon.kind != "wagon" or wagon.leg or wagon.replacement
                or not wagon.order_id or not wagon.job or wagon.job.finish is not None
                or not (blocked := wagon.blocked_edge or wagon.queued_edge)
                or game.economy.destination(wagon) != town or wagon.held_since is not None):
            continue
        order = state.orders[wagon.order_id]
        alternatives = {}
        for edge in game.navigation.adjacent[town]:
            if edge == blocked or not game.navigation.physical(edge):
                continue
            quote = preview(game, faction, wagon.id, town, delivery=True, entrance=edge)
            if quote["reachable"] and blocked not in quote["route"]:
                alternatives[edge] = {field: quote[field] for field in ("route", "finish", "fee_wood", "queue_seconds")}
        recovery = {}
        if wagon.node != home:
            back = preview(game, faction, wagon.id, home, return_node="")
            if back["reachable"] and blocked not in back["route"]:
                recovery = {field: back[field] for field in ("route", "arrives", "fee_wood")}
                recovery["node"] = home
        gate = spec.edges[blocked].gate
        entry = {"edge": blocked, "deadline": order.deadline, "detours": alternatives, "home": recovery}
        result[wagon.id] = entry
        if (wagon.blocked_reason != "gate_contested" or gate != wagon.node or town not in spec.edges[blocked].ends):
            continue
        # A lower bound conditional on winning this contest. No forecast of
        # the opponent's orders, hidden traffic, or future gate ownership.
        power, _ = game.territory.guard_power(gate)
        own = power.get(faction, 0)
        rival = max((n for side, n in power.items() if side != faction), default=0)
        if not own or own != rival:
            continue
        candidates = []
        for guard in state.squads.values():
            if (guard.faction != faction or guard.kind != "guard" or guard.escort or guard.hungry
                    or guard.replacement or guard.leg or guard.job or guard.stance != "idle"):
                continue
            route = game.navigation.route(guard, gate, start=state.second + 1, visible_units=visible)
            if route:
                candidates.append((route.arrival, guard.id))
        if candidates:
            arrival, guard_id = min(candidates)
            clears = arrival + spec.pressure_seconds
            finish = clears + game.navigation.duration(blocked, clears, visible) + spec.transfer_seconds
            entry["relief"] = {"guard": guard_id, "arrival": arrival, "clears": clears, "finish": finish}
    return result


def snapshot(game: Game, faction: str = "", *, observer: bool = False) -> dict:
    state, scenario = game.state, game.scenario
    visible = set(scenario.nodes) if observer else game.visible_nodes(faction)
    units = {}
    for unit in state.squads.values():
        if observer or unit.faction == faction:
            details = unit.model_dump(exclude={"load_events", "trip_events"})
            if scenario.camp_orders and unit.kind == "worker" and unit.faction == faction:
                details["camp_orders"] = worker_orders(game, unit)
            if hold_action := unit.hold_action:
                details["hold_action"] = hold_action
            policy = unit.dispatch
            if (policy and unit.node == policy["source"] and unit.job is None
                    and unit.leg is None and unit.replacement is None):
                loading = game.market.grain_loading(unit, unit.node, policy["min_grain"])
                details["dispatch_loading"] = {**loading.view(), "source": unit.node,
                                               "source_available": game.economy.can_stock(unit.faction, unit.node)}
            if unit.job and unit.job.command_id:
                receipt = state.receipts.get(game.key(unit.faction, unit.job.command_id))
                if receipt and receipt.status == "accepted" and receipt.evidence:
                    source = command_source(game, game.event(receipt.evidence).data)
                    if source:
                        details["job_origin"] = {"source": source, "evidence": receipt.evidence}
            units[unit.id] = details
        elif unit.node in visible:
            units[unit.id] = public_unit(unit, state.second)
    guards = [unit for unit in state.squads.values() if unit.kind == "guard" and (observer or unit.faction == faction)]
    shortages = guard_shortages(game, guards)
    visible_units = None if observer else set(units)
    for unit in state.squads.values():
        if unit.blocked_reason == "awaiting_recipient" and (observer or unit.faction == faction):
            if recovery := missed_relief_return(game, unit, visible_units):
                units[unit.id]["missed_relief_return"] = recovery
    for guard in guards:
        units[guard.id]["supply"] = supply_forecast(game, guard, shortages.get(guard.id), visible_units)
    rescue = freight_rescue(game, faction, units) if faction and not state.intermission else {}
    relief = guard_relief_quotes(game, faction, units) if faction else {}
    past = {unit_id: deepcopy(value) for unit_id, value in state.sightings.get(faction, {}).items()
            if unit_id not in units}
    permits = {}
    for id_, permit in state.permits.items():
        if observer or faction in {permit.buyer, permit.seller}:
            status, suspension = permit_status(game, permit)
            permits[id_] = {**permit.model_dump(), "status": status, "suspension": suspension}
    orders = {}
    for id_, order in state.orders.items():
        if order.season != state.season and order.state != "delivered":
            continue
        private = (set() if observer or order.faction == faction else
                   {"unit", "route", "open_since", "manifest", "operating_routes"})
        orders[id_] = order.model_dump(exclude=private)
        if faction and order.state == "open":
            orders[id_]["claim_blocker"] = game.market.claim_blocker(faction, order)
    edges = {}
    interruptions = {}
    if state.blocked_edges:
        for event in reversed(state.events):
            if event.kind == "road.obstructed" and event.data["edge"] in state.blocked_edges:
                interruptions.setdefault(event.data["edge"], event.id)
                if len(interruptions) == len(state.blocked_edges):
                    break
    queued = sorted((unit for unit in state.squads.values() if unit.queued_edge and unit.id in units),
                    key=lambda unit: (unit.queued_since, game.priority(unit.faction), unit.id))
    wagon = next((u for u in state.squads.values() if u.faction == faction and u.kind == "wagon"), None)
    for id_, edge in scenario.edges.items():
        access = {}
        if wagon:
            for node in edge.ends:
                result = game.navigation.access(wagon, id_, node, state.second)
                access[node] = {"allowed": result.allowed, "reason": result.reason, "permit": result.permit}
        edges[id_] = {
            "ends": edge.ends, "seconds": game.navigation.duration(id_), "gate": edge.gate, "project": edge.project,
            "open": game.navigation.physical(id_), "shared": game.navigation.shared(id_), "access": access,
            "obstructed": id_ in state.blocked_edges, "obstruction_receipt": interruptions.get(id_, 0),
            **({"boarding": {**edge.boarding.model_dump(), "next_entry": edge.boarding.next_entry(state.second)}}
               if edge.boarding else {}),
            **({"wagon_escort": True} if edge.wagon_escort else {}),
            "queue": [unit.id for unit in queued if unit.queued_edge == id_],
        }
    events = []
    for event in reversed(state.events):
        if observer or not event.audience or faction and faction in event.audience:
            events.append(event_view(game, event, faction, observer=observer, include_audience=True))
        if len(events) >= 45:
            break
    notes = [note for note in state.notes.values() if observer or not note["audience"] or faction in note["audience"]]
    reports = deepcopy(notes[-24:])
    for report in reports:
        if report["event"] == "works.benefit" and not observer and faction != report["subject"]["beneficiary"]:
            season_time(report, report["subject"]["season"], game)
        project_event_details(game, report["event"], report["subject"], None if observer else faction)
        present_report(game, report)
    controls = {id_: {"kind": control.kind, "epoch": control.epoch,
                      **({"order_cooldown": control.order_cooldown} if observer or id_ == faction else {})}
                for id_, control in state.control.items()}
    plan = state.plans.get(faction, {}) if faction else {}
    if receipt := plan.get("receipt"):
        source = game.event(receipt)
        outcomes = []
        for command_id in source.data["commands"]:
            if outcome := state.receipts.get(game.key(faction, command_id)):
                outcomes.append(outcome.model_dump())
        plan = {**plan, "season": source.season, "began": source.data["began"], "outcomes": outcomes}
    valley = game.valley.view(faction, observer) if scenario.valley else {}
    if faction and not observer and scenario.valley and scenario.valley.post_policy:
        valley["post_plan"] = game.valley.post_plan(faction, units)
    fair = game.fair.view(faction) if state.fair and state.fair.faction == faction else {}
    opportunities = command_opportunities(units, fair) if faction and not observer else {}
    convoys = convoy_quotes(game, faction) if faction and not observer and not state.intermission else []
    return {
        "title": scenario.title, "map_id": scenario.map_id, "revision": state.revision, "world_second": state.second,
        "assurance": game.assurances.view(faction, observer),
        **({"fair": fair} if fair else {}),
        **({"command_opportunities": opportunities} if opportunities else {}),
        **({"freight_rescue": rescue} if rescue else {}),
        **({"convoy_quotes": convoys} if convoys else {}),
        **({"valley": valley} if valley else {}),
        "paused": state.paused, "intermission": state.intermission, "speed": scenario.seconds_per_wall_second,
        "season": state.season, "season_began": state.began, "season_end": game.season_end,
        "campaign_seasons": scenario.campaign_seasons, "titles_to_win": scenario.titles_to_win,
        "distinct_exits_to_win": scenario.distinct_exits_to_win, "min_deliveries": scenario.min_deliveries,
        "stable_route_seconds": scenario.stable_route_seconds,
        "campaign": campaign_progress(game, faction) if faction else {},
        "guard_relief": relief, "gate_logistics": gate_logistics(game, faction, units, relief) if faction else {},
        "permit_seconds": scenario.permit_seconds, "permit_fee": scenario.permit_fee,
        "permit_fee_limit": MAX_PERMIT_FEE, "permit_deposit": scenario.surety,
        "faction": faction, "control": controls,
        "factions": {id_: {"name": spec.name, "home": spec.home, "policy": spec.policy,
                           "preferred_gate": spec.preferred_gate} for id_, spec in scenario.factions.items()},
        "unit_capacities": {kind: spec.capacity for kind, spec in scenario.units.items()},
        "recruitment": {kind: {"limit": spec.limit, "cost": dict(spec.cost)}
                        for kind, spec in scenario.units.items()},
        "guard_recruitment": {"cost": dict(scenario.units["guard"].cost), "limit": scenario.units["guard"].limit,
                              "seconds": scenario.units["guard"].training_seconds,
                              "pressure_seconds": scenario.pressure_seconds},
        "market": {"node": scenario.market.node, "grain": game.economy.stock(
            scenario.market.owner, scenario.market.node, "grain"), "reward_wood": state.market_reserve,
            "missed": state.unmet_food, "diversion": deepcopy(state.diversion) if state.diversion.get("season") == state.season else {}},
        "units": units, "sightings": past, "visible_nodes": sorted(visible), "edges": edges,
        "nodes": {id_: {**site.model_dump(),
                        **({"secure_side": "", "secure_since": 0, "advantage_side": "", "advantage_since": 0}
                           if scenario.valley and id_ not in visible else {}),
                        **({"guard_power": game.territory.guard_power(id_)[0]} if id_ in visible and site.contested else {}),
                        "name": scenario.nodes[id_].name,
                        "contestable": scenario.nodes[id_].contestable,
                        "stock_available": bool(faction and game.economy.can_stock(faction, id_)),
                        "ledger": scenario.nodes[id_].ledger, "outpost": state.outposts.get(id_, "")}
                  for id_, site in state.sites.items()},
        "stocks": {node: deepcopy(accounts) if observer else dict(accounts.get(faction, {}))
                   for node, accounts in state.stocks.items()},
        "orders": orders, "permits": permits,
        "exchanges": {id_: exchange.model_dump() for id_, exchange in state.exchanges.items()
                      if observer or faction in {exchange.proposer, exchange.partner}},
        "projects": {id_: project_view(game, id_, None if observer else faction, visible_units) for id_ in state.projects},
        "receipts": {
            receipt.command_id: receipt.model_dump()
            for key, receipt in list(state.receipts.items())[-150:]
            if faction and key.startswith(faction + "/")
        },
        "books": [{**deepcopy(book), **({"honor_reasons": honor_reasons(book)} if "honors" in book else {})}
                  for book in state.books], "handoff": season_handoff(game, faction, observer),
        "events": list(reversed(events)), "reports": reports,
        "plan": deepcopy(plan),
        **({"industry": game.industry.view(faction, observer)} if state.charters else {}),
    }


def preview(game: Game, faction: str, unit_id: str, target: str, *, route: list[str] | None = None,
            delivery: bool = False, entrance: str = "", return_node: str | None = None,
            return_exit: str = "", dispatch: bool = False, min_grain: int = 2, max_fee: int = 1,
            order_id: str = "", after_repair: str = "", with_escort: bool = False) -> dict:
    unit = game.state.squads.get(unit_id)
    require(unit and unit.faction == faction, "unknown_owned_unit")
    require(target in game.scenario.nodes, "unknown_node")
    require(not after_repair or game.scenario.valley and after_repair in game.scenario.valley.gate_order
            and not dispatch, "invalid_repair_entrance")
    if after_repair:
        require(target == game.scenario.market.node and entrance in ("", after_repair)
                and (route is None or route and route[-1] == after_repair), "invalid_repair_entrance")
        if route is None:
            entrance = after_repair
    require(not entrance or route is None and entrance in game.navigation.adjacent[target], "invalid_entrance")
    return_site = game.scenario.factions[faction].home if return_node is None else return_node
    require(not return_site or return_site in game.scenario.nodes, "unknown_node")
    require(not return_exit or return_site and return_site != target
            and return_exit in game.navigation.adjacent[target], "invalid_return_exit")
    current = unit.replacement or unit.job
    action = "move"
    if unit.job and unit.job.kind in ROUTABLE_JOBS and game.economy.destination(unit) == target:
        action = "reroute" if unit.job.finish is None else "wait"
    data = {
        "unit": unit.id, "target": target, "second": game.state.second, "version": unit.version,
        "replaces": current.command_id if current else "", "command_action": action,
        "explicit_route": route is not None or bool(entrance),
        "range_known": target in game.visible_nodes(faction),
    }
    if dispatch:
        require(unit.kind == "wagon" and target == game.scenario.market.node
                and return_site and return_site != target and not order_id, "requires_wagon_and_return_to_source")
        require(min_grain >= 0 and max_fee >= 0, "invalid_dispatch_limits")
        return dispatch_preview(game, unit, data, return_site, route, entrance, return_exit, min_grain, max_fee)
    spec = game.scenario.market
    food = spec.food_per_order
    if order_id:
        require(delivery and target == spec.node, "order_not_open")
        require(unit.kind == "wagon" and unit.leg is None, "requires_wagon_at_node")
        order = game.state.orders.get(order_id)
        blocker = game.market.claim_blocker(faction, order)
        require(not blocker, blocker)
        food = order.food
        data["order"] = order.id
    if unit.leg and unit.leg.blocked_since is not None:
        planned = game.navigation.route(unit, target, explicit=route, strict=False, queue=False, entrance=entrance)
        return {**data, "reachable": False, "route": planned.edges if planned else [],
                "reason": "travel_suspended", "blocked": [
                    {"edge": unit.leg.edge, "node": unit.leg.origin, "reason": "travel_suspended"},
                ]}
    # A claim or change to an active order enters the command queue for the
    # next tick. A leg already in progress still fixes the next departure.
    acceptance = game.state.second + int(not unit.leg and (delivery or bool(unit.order_id)))
    start = unit.leg.arrives if unit.leg else acceptance
    if delivery and unit.cargo.get("grain", 0) < food:
        place = unit.leg.destination if unit.leg else unit.node
        amount = food - unit.cargo.get("grain", 0)
        if game.economy.cargo_room(unit, "grain") < amount:
            return {**data, "reachable": False, "route": [], "reason": "requires_empty_or_grain_cargo"}
        if (not game.economy.can_stock(faction, place)
                or game.economy.stock(faction, place, "grain") < amount):
            return {**data, "reachable": False, "route": [], "reason": "insufficient_local_grain"}
        start += game.scenario.transfer_seconds
    seen = game.visible_nodes(faction)
    unit_scope = {other.id for other in game.state.squads.values() if other.faction == faction or other.node in seen}
    reachable = game.navigation.route(unit, target, start=start, explicit=route, visible_units=unit_scope,
                                      entrance=entrance, after_repair=after_repair, with_escort=with_escort)
    if reachable:
        finish = reachable.arrival + (game.scenario.transfer_seconds if delivery else 0)
        returning = (game.navigation.route(unit, return_site, origin=target, start=finish, visible_units=unit_scope,
                                           departure=return_exit, with_escort=with_escort) if return_site else None)
        origin = unit.leg.destination if unit.leg else unit.node
        tolls = game.market.route_tolls(unit, reachable.edges, start, origin=origin, visible_units=unit_scope,
                                       after_repair=after_repair, with_escort=with_escort)
        if delivery and returning:
            tolls.update(game.market.route_tolls(unit, returning.edges, finish, origin=target,
                                                 visible_units=unit_scope, with_escort=with_escort))
        order = game.state.orders.get(unit.order_id)
        deadline = order.deadline if order else min(game.season_end, acceptance + spec.order_seconds)
        cycle_end = finish if not return_site else returning.arrival if returning else None
        edges = [*reachable.edges, *(returning.edges if returning else [])]
        data["range_known"] = data["range_known"] and all(
            set(game.scenario.edges[edge].ends) <= seen for edge in edges)
        bounty = game.state.diversion
        bonus = int(delivery and finish <= deadline and bool(reachable.edges) and bounty.get("state") == "open"
                    and reachable.edges[-1] in bounty["alternatives"])
        return {**data, "reachable": True, "route": reachable.edges, "arrives": reachable.arrival,
                "diversion_wood_if_first": bonus,
                "finish": finish, "queue_seconds": reachable.wait,
                "return_arrives": returning.arrival if returning else None,
                "return_route": returning.edges if returning else [], "return_node": return_site,
                "return_queue_seconds": returning.wait if returning else None,
                "round_trip_seconds": cycle_end - game.state.second if cycle_end is not None else None,
                "reward_node": (return_site or target) if delivery else "",
                "permit_fees": tolls, "fee_wood": sum(tolls.values()),
                "deadline": deadline if delivery else None}
    planned = game.navigation.route(unit, target, start=start, explicit=route, strict=False, queue=False, entrance=entrance)
    reasons = []
    node = unit.leg.destination if unit.leg else unit.node
    if planned:
        for edge in planned.edges:
            entry = game.navigation.access(unit, edge, node, game.state.second)
            if not entry.allowed:
                reasons.append({"edge": edge, "node": node, "reason": entry.reason})
            node = game.scenario.edges[edge].other(node)
    return {**data, "reachable": False, "route": planned.edges if planned else [],
            "reason": reasons[0]["reason"] if reasons else "no_route", "blocked": reasons}


def dispatch_preview(game: Game, unit: Squad, data: dict, source: str, route: list[str] | None,
                     entrance: str, return_exit: str, min_grain: int, max_fee: int) -> dict:
    nav, economy, scenario = game.navigation, game.economy, game.scenario
    faction, town, now = unit.faction, scenario.market.node, game.state.second
    seen = game.visible_nodes(faction)
    scope = {other.id for other in game.state.squads.values() if other.faction == faction or other.node in seen}
    origin = unit.leg.destination if unit.leg else unit.node
    start = unit.leg.arrives if unit.leg else now
    loading = game.market.grain_loading(unit, source, min_grain)
    load = loading.load_grain
    stored = unit.cargo.get("wood", 0)
    details = {**data, "dispatch": True, "command_action": "dispatch", "return_node": source,
               **loading.view(), "min_grain": min_grain, "max_fee": max_fee}
    if unit.leg and unit.leg.blocked_since is not None:
        return {**details,
                "configurable": False, "reachable": False, "reason": "travel_suspended",
                "setup_route": [], "source_arrives": None, "route": [], "arrives": None, "finish": None,
                "deadline": None, "queue_seconds": None, "return_route": [], "return_arrives": None,
                "return_queue_seconds": None, "setup_fee_wood": 0, "fee_wood": 0, "permit_fees": {}}
    inbound = nav.route(unit, source, origin=origin, start=start, visible_units=scope)
    setup = inbound or nav.route(unit, source, origin=origin, start=start, strict=False, queue=False)
    pickup = setup.arrival if setup else start
    depart = pickup + (scenario.transfer_seconds if load or stored else 0)
    outbound = nav.route(unit, town, origin=source, start=depart, explicit=route,
                         entrance=entrance, visible_units=scope)
    planned = outbound or nav.route(unit, town, origin=source, start=depart, explicit=route,
                                    entrance=entrance, strict=False, queue=False)
    finish = planned.arrival + scenario.transfer_seconds if planned else depart
    returning = nav.route(unit, source, origin=town, start=finish, departure=return_exit, visible_units=scope)
    planned_return = returning or nav.route(unit, source, origin=town, start=finish, departure=return_exit,
                                            strict=False, queue=False)
    setup_tolls = (game.market.route_tolls(unit, inbound.edges, start, origin=origin, visible_units=scope)
                   if inbound else {})
    tolls = (game.market.route_tolls(unit, outbound.edges, depart, origin=source, visible_units=scope)
             if outbound else {})
    if returning:
        tolls.update(game.market.route_tolls(unit, returning.edges, finish, origin=town, visible_units=scope))
    deadline = min(game.season_end, pickup + scenario.market.order_seconds)
    room = economy.storage_room(faction, source)
    available = economy.can_stock(faction, source)
    reason = ""
    if not available:
        reason = "return_storage_unavailable"
    elif not inbound:
        reason = "no_route_to_source"
    elif room is not None and room + (load if not loading.shortfall else 0) < stored:
        reason = "return_storage_full"
    elif loading.shortfall:
        reason = "insufficient_local_grain"
    elif not outbound or finish > deadline:
        reason = "no_route_within_deadline"
    elif not returning:
        reason = "no_legal_return"
    elif max(sum(setup_tolls.values()), sum(tolls.values())) > max_fee:
        reason = "permit_budget"
    edges = [edge for leg in (setup, planned, planned_return) if leg for edge in leg.edges]
    return {
        **details,
        "configurable": bool(available and setup and planned and planned_return),
        "reachable": bool(inbound and outbound and returning), "reason": reason,
        "setup_route": setup.edges if setup else [], "source_arrives": inbound.arrival if inbound else None,
        "route": planned.edges if planned else [], "arrives": outbound.arrival if outbound else None,
        "finish": finish if outbound else None, "deadline": deadline,
        "queue_seconds": outbound.wait if outbound else None,
        "return_route": planned_return.edges if planned_return else [],
        "return_arrives": returning.arrival if returning else None,
        "return_queue_seconds": returning.wait if returning else None,
        "permit_fees": tolls, "fee_wood": sum(tolls.values()), "setup_fee_wood": sum(setup_tolls.values()),
        "range_known": all(set(scenario.edges[edge].ends) <= seen for edge in edges),
    }
