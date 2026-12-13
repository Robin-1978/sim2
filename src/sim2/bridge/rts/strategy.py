"""Campaign memory and commitment checks derived only from a commander's own view."""
from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from ...platform.rts.state import Command, RuleError

if TYPE_CHECKING:
    from ...platform.rts.service import Session

MANDATE_SECONDS = 480
PATHS = ("commerce", "defense", "works")
TRIGGERS = ("route_lost", "ration_crisis", "window_closed", "season_lost", "stalled")
STRATEGY_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "path": {"type": "string", "enum": list(PATHS)},
        "fallback": {"type": "string", "enum": list(PATHS)},
        "switch_if": {"type": "string", "enum": list(TRIGGERS)},
        "milestone": {"type": "string", "minLength": 1, "maxLength": 72},
        "next_season": {"type": "string", "minLength": 1, "maxLength": 72},
    },
    "required": ["path", "fallback", "switch_if", "milestone", "next_season"],
}
BRIEF = """Use strategic_review. Commit to a strategy for this edition: path, fallback, switch_if,
milestone (a measurable result this season) and next_season (what assets to keep and exploit next season).
Write the two short commitments in Chinese. Pursue the standing plan across turns, not a new objective
each turn. When a condition fires compare the alternative, lost time and committed jobs before pivoting.
Use the last book and previous pledge at season changes. If stalled, check the missing step
in objectives. Complete it using a feasible draft now or switch to an open fallback. A haul
to a project site alone is not a contribution: use a project draft. Do not count a self-authored
milestone as progress. Aim for the full qualifying points, not a single order.
To change a viable path mid-season without a new trigger, confirm the same candidate on two
consecutive reviews. Until then pursue active. A new trigger or closed window permits immediate change. An accepted command is not a delivery or honor.
Handle urgent food or transport setbacks without abandoning a viable long-term objective. Check
remaining grain, timber and time before starting new projects. Use only commerce in freight scoring. In valley, a commerce win requires BOTH enough points AND
an operating route. Building alone cannot earn works: two different rivals must actually use it.
Do not hold a wagon unless you can identify a concrete gain over continuing.
Use move(target,route) without return_node, guard(target), haul(source,target,resource,amount,return_node,repeat).
Use stocks[source] for pickups. Node timber is standing forest, not warehouse stock. An
awaiting_stock haul will wait indefinitely without a producer or inbound shipment. Prefer
inspection on your signed road at a season change over hauling extra timber.
Both endpoints must be different node IDs. Use unit_capacities. Only issue the immediate step now. Later steps require fresh quotes. Don't repeat a rejected action
until the cited obstacle changes. Use behavior_choice only if the proposed actions suit this plan."""


def signed_guests(valley: dict, facility: dict) -> list[str]:
    """Only promises on the current signature survive a repair."""
    return sorted({p["guest"] for p in valley.get("compacts", {}).get("records", {}).values()
                   if p["state"] == "signed" and p["sponsor"] == facility["steward"]
                   and p["edge"] == facility["edge"] and p["signature"] == facility["version"]})


def preserve_signature(view: dict, road: dict, *, wait_for_review: bool = True) -> bool:
    """Hold an inspected signature while a new invitation can still be answered."""
    if not road["eligible"] or road["steward"] != view["faction"]:
        return False
    if road["beneficiaries"] or len(signed_guests(view["valley"], road)) >= 2:
        return True
    # A continuous order runs between two model decisions. Leave time for
    # both the sponsor's invitation and the guest's subsequent answer.
    return wait_for_review and renewal_window(view, road)


def renewal_window(view: dict, road: dict) -> bool:
    if not view["books"] or view["world_second"] - view["season_began"] >= 2 * MANDATE_SECONDS:
        return False
    previous = view["books"][-1].get("works_result", {}).get("versions", [])
    return any(r["edge"] == road["edge"] and r["version"] == road["version"]
               and r["steward"] == view["faction"] and len(r["beneficiaries"]) >= 2 for r in previous)


def assessment(view: dict, preferred: str) -> dict:
    side, now, season = view["faction"], view["world_second"], view["season"]
    valley = view.get("valley", {})
    end = view["season_end"]
    cutoff = end - view["stable_route_seconds"]
    history = []
    for book in view["books"][-3:]:
        row = book["standings"][side]
        history.append({"season": book["season"], "delivered": row["delivered"], "gap": row["reason"],
                        "honors": [k for k, v in book.get("honors", {"commerce": book["winner"]}).items() if v == side]})
    own = [u for u in view["units"].values() if u["faction"] == side]
    orders = [o for o in view["orders"].values() if o["season"] == season and o["faction"] == side]
    delivered = [o for o in orders if o["state"] == "delivered"]
    routes = [path for order in delivered if order["delivered"] <= cutoff
              for path in (order.get("operating_routes") or [order])
              if path.get("open_since") is not None and path["open_since"] <= cutoff]
    objectives = {"commerce": {"unloaded": len(delivered), "required_points": view["min_deliveries"],
                               "keep_open_from": cutoff, "stable_candidates": len(routes)}}
    closed = {"commerce": now >= cutoff and not routes}
    # Observe outcomes across planning calls. Reissued commands do not reset the timer.
    progress = {"commerce": [len(delivered), len(routes)]}
    if valley:
        defense = valley["defense"][side]
        remaining = max(0, valley["required_seconds"] - max(
            (p["seconds"] for p in defense["pairs"].values()), default=0))
        relief = {u["job"]["details"]["recipient"] for u in own
                  if (u.get("job") or {}).get("details", {}).get("recipient") and not u.get("blocked_reason")}
        uncovered = [{"guard": u["id"], "node": u["node"], "shortage": u["supply"]["shortage_at"]}
                     for u in own if u["kind"] == "guard" and u["id"] not in relief
                     and (u.get("supply") or {}).get("shortage_at") is not None]
        objectives["defense"] = {"hold": valley["main_post"], "pair_seconds_left": remaining,
                                 "without_supply_line": uncovered,
                                 "main_contested": view["nodes"][valley["main_post"]].get("contested", False),
                                 "qualified": defense["qualified"], "holds_main": defense["holds_main"]}
        closed["defense"] = not defense["qualified"] and now + remaining > end
        signed = [f for f in valley["works"]["facilities"] if f["steward"] == side]
        partners = {f["edge"]: signed_guests(valley, f) for f in signed}
        objectives["works"] = {"signed": [{"edge": f["edge"], "eligible": f["eligible"],
                                           "partners": partners[f["edge"]], "users": sorted(f["beneficiaries"]),
                                           "rivals_still_needed": max(0, 2 - len(f["beneficiaries"]))}
                                          for f in signed], "requirement": "two distinct rivals on one facility"}
        projects = [{"project": key, "own_wood": project["investment"].get(side, 0),
                     "remaining_wood": project["wood"] - sum(project["investment"].values()),
                     "work_left": project["work_seconds"] - project["progress"]}
                    for key, project in view["projects"].items() if project["state"] in {"approved", "building"}]
        objectives["works"]["construction"] = projects
        objectives["works"]["defer_repairs"] = [
            f["edge"] for f in signed if f["worn"] and preserve_signature(view, f)]
        objectives["works"]["other_leaders"] = [
            rival for rival, score in valley["standings"].items() if rival != side
            and score["seasons"] >= valley["standings"][side]["seasons"] and score["seasons"]]
        progress["defense"] = [remaining, defense["qualified"], defense["holds_main"]]
        progress["works"] = [projects, objectives["works"]["signed"]]
    last = view["plan"]
    incumbent = last.get("strategy", {})
    edition = valley.get("edition", 1)
    if incumbent.get("edition") != edition or last.get("epoch") != view["control"][side]["epoch"]:
        incumbent = {}
    active = incumbent.get("path", preferred)
    since = now
    if incumbent.get("season") == season and incumbent.get("progress") == progress.get(active):
        since = incumbent.get("progress_since", now)
    qualified = {"commerce": len(delivered) >= view["min_deliveries"] and bool(routes),
                 "works": any(f["eligible"] and len(f["beneficiaries"]) >= 2 for f in signed) if valley else False,
                 "defense": bool(valley and defense["qualified"] and defense["holds_main"])}
    awaiting_use = active == "works" and valley and end - now >= 720 and any(
        f["eligible"] and len(set(f["beneficiaries"]) | set(partners[f["edge"]])) >= 2 for f in signed)
    threats = {
        "stalled": now - since >= 720 and not qualified.get(active) and not awaiting_use,
        "window_closed": closed.get(active, False),
        "route_lost": any(u.get("order_id") and u.get("blocked_reason") not in ("", "busy", None) for u in own),
        "ration_crisis": any(u.get("hungry") for u in own),
        "season_lost": bool(incumbent and last["season"] < season and history and not history[-1]["honors"]),
    }
    alerts = [k for k, v in threats.items() if v]
    fresh = set(alerts) - set(incumbent.get("alerts", []))
    if (not qualified.get(active) and incumbent.get("fallback") in objectives and incumbent.get("switch_if") in fresh
            and not closed.get(incumbent["fallback"])):
        active = incumbent["fallback"]
    if closed.get(active):
        active = next((k for k in (preferred, *objectives) if not closed.get(k)), active)
    urgent = bool(fresh or incumbent.get("season") != season or incumbent.get("path") != active)
    return {"urgent": urgent, "second": now, "progress": progress, "progress_since": since, "closed": [k for k in closed if closed[k]],
            "edition": edition, "season": season, "previous": incumbent, "active": active, "alerts": alerts,
            "objectives": objectives, "books": history, "home_stock": view["stocks"][view["factions"][side]["home"]],
            "campaign_gap": valley.get("standings", {}).get(side, {}),
            "review_at": min([end, *[t for t in [cutoff, *(u.get("next_ration") for u in own),
                                 *(o.get("deadline") for o in orders if o["state"] != "delivered")]
                                     if t and t > now]])}


def commitment(review: dict, choice: dict | None) -> dict:
    """Only retain the current edition's pledge, not a chain of nested model text."""
    old = review["previous"]
    path = review["active"]
    candidate = ""
    if (choice and choice.get("path") in review["objectives"] and choice.get("fallback") in review["objectives"]
            and choice["path"] not in review["closed"]):
        desired = choice["path"]
        if not review["urgent"] and desired != path and desired != old.get("candidate"):
            candidate = desired
            choice = old
        else:
            path = desired
    else:
        choice = old if old.get("path") == path else {}
    history = list(old.get("record", []))
    if old and old.get("season") != review["season"]:
        history.append({"season": old["season"], "path": old["path"], "pledge": old.get("next_season", ""),
                        "earned": review["books"][-1]["honors"] if review["books"] else []})
    same = old.get("path") == path and old.get("season") == review["season"]
    return {**choice, "progress": review["progress"][path],
            "progress_since": review["progress_since"] if same else review["second"],
            "candidate": candidate, "edition": review["edition"], "path": path,
            "season": review["season"], "record": history[-2:],
            "since_season": old.get("since_season", review["season"]) if old.get("path") == path else review["season"],
            "review_at": review["review_at"], "alerts": review["alerts"],
            "pivots": old.get("pivots", 0) + int(bool(old) and old["path"] != path)}


def _offer_blocker(command: Command, view: dict) -> str:
    if command.action == "inspect":
        facilities = view.get("valley", {}).get("works", {}).get("facilities", [])
        if any(f["edge"] == command.parameters.get("edge") and f["steward"] == view["faction"]
               and f["eligible"] for f in facilities):
            return "already_inspected"
    if command.action == "dispatch" and "wait_until" in command.parameters:
        until = command.parameters["wait_until"]
        if type(until) is not int or not view["world_second"] < until < view["season_end"]:
            return "invalid_dispatch_window"
    if command.action == "dispatch" and command.parameters.get("compact"):
        trips = view.get("valley", {}).get("compacts", {}).get("trips", [])
        if not any(t["unit"] == command.object_id and t["parameters"] == command.parameters for t in trips):
            return "compact_changed"
    if command.action == "compact":
        offers = view.get("valley", {}).get("compacts", {}).get("options", {})
        if not any(o["object_id"] == command.object_id and o["parameters"] == command.parameters
                   for o in offers.values()):
            return "compact_changed"
    if command.action == "establish":
        options = view.get("industry", {}).get("options", [])
        if not any(item["object_id"] == command.object_id and item["parameters"] == command.parameters
                   for item in options):
            return "charter_unavailable"
    if command.action == "accept_permit":
        permit = view["permits"].get(command.object_id)
        tick = view["world_second"] + 1
        if (not permit or permit["state"] != "offered" or permit["version"] != command.if_version
                or permit["until"] <= tick or permit["proposed_by"] == view["faction"]):
            return "cannot_accept_permit"
        if permit["starts"] and permit["starts"] < tick:
            return "agreement_start_elapsed"
        if permit["node"] in view["visible_nodes"]:
            site = view["nodes"][permit["node"]]
            if (site["controller"] != permit["seller"] or site["contested"]
                    or site.get("vacant_since") is not None):
                return "requires_staffed_gate"
    return ""


def missing_pickup(view: dict, unit: dict, args: dict) -> bool:
    """A visible resource deposit alone cannot supply a wagon."""
    source = args.get("source", unit.get("node"))
    resource = args.get("resource", args.get("cargo", "wood"))
    amount = args.get("amount", 1)
    if (args.get("already_loaded") or not isinstance(source, str) or not isinstance(resource, str)
            or not isinstance(amount, int) or source not in view["stocks"]):
        return False
    if view["stocks"][source].get(resource, 0) >= amount:
        return False
    # Preserve a recurring home supply circuit while its next load is being produced.
    if source == view["factions"][view["faction"]]["home"] and args.get("repeat"):
        return False
    for other in view["units"].values():
        job = other.get("job") or {}
        details = job.get("details", {})
        if (other["faction"] == view["faction"] and other["id"] != unit["id"]
                and job.get("target") == source and job["kind"] in {"collect", "haul"}
                and details.get("resource") == resource and not details.get("recipient")):
            return False
    return True


def recheck(commands: list[Command], view: dict, screened: list[dict],
            session: Session | None = None) -> list[Command]:
    """Never silently retarget a stale replacement. Return a reason for the next review."""
    valid = []
    own = [u for u in view["units"].values() if u.get("faction") == view["faction"]]
    committed = Counter(u["kind"] for u in own)
    committed.update(u["job"]["target"] for u in own if (u.get("job") or {}).get("kind") == "train")
    home = view.get("factions", {}).get(view["faction"], {}).get("home")
    balance = Counter(view.get("stocks", {}).get(home, {}))
    rejected = {c.object_id: reason for c in commands if (reason := _offer_blocker(c, view))}
    for c in commands:
        reason = rejected.get(c.object_id)
        permit = c.parameters.get("requires_permit")
        if not reason and isinstance(permit, str) and permit in rejected:
            reason = "required_permit_inactive"
        if reason:
            screened.append({"object": c.object_id, "action": c.action, "reason": reason})
            continue
        unit = view["units"].get(c.object_id)
        if not unit or c.if_version is None:
            valid.append(c)
            continue
        # The simulation settles completed legs, jobs and rations before orders.
        tick = view["world_second"] + 1
        leg, job = unit.get("leg") or {}, unit.get("job") or {}
        due = (leg.get("arrives") == tick and leg.get("blocked_since") is None
               or job.get("finish") == tick or unit.get("next_ration") == tick)
        if unit.get("version") != c.if_version or due:
            screened.append({"object": c.object_id, "action": c.action, "reason": "unit_changed_during_planning"})
            continue
        if c.action in {"train", "camp_order"} and view.get("recruitment"):
            kind = c.parameters.get("kind")
            if c.action == "camp_order":
                choices = unit.get("camp_orders", {}).get("choices", [])
                kind = next((d["parameters"]["kind"] for d in choices
                             if d["id"] == c.parameters.get("order") and d["action"] == "train"), None)
            if isinstance(kind, str) and (terms := view["recruitment"].get(kind)):
                cost = Counter(terms["cost"])
                if committed[kind] >= terms["limit"] or not cost <= balance:
                    reason = "unit_limit" if committed[kind] >= terms["limit"] else "insufficient_stock"
                    screened.append({"object": c.object_id, "action": c.action, "reason": reason})
                    continue
                committed[kind] += 1
                balance.subtract(cost)
        if c.action in {"move", "guard"} and c.parameters.keys() - {"target", "route"}:
            screened.append({"object": c.object_id, "action": c.action, "reason": "use_target_and_route_only"})
            continue
        if c.action == "claim" and session and not any(
            other.action in {"escort", "accept_permit", "offer_permit"} for other in commands
        ):
            args = c.parameters
            order, route = args.get("order"), args.get("route")
            reason = ""
            if not isinstance(order, str) or not order:
                reason = "order_not_open"
            elif route is not None and (not isinstance(route, list) or not all(isinstance(r, str) for r in route)):
                reason = "invalid_route"
            elif not args.get("requires_permit"):
                try:
                    quote = session.forecast(view["faction"], c.object_id, view["market"]["node"],
                                             delivery=True, order_id=order, route=route)
                    if not quote["reachable"]:
                        reason = quote.get("reason") or "no_route"
                    elif quote["finish"] > quote["deadline"]:
                        reason = "selected_route_misses_deadline" if route else "no_route_within_deadline"
                except RuleError as error:
                    reason = str(error)
            if reason:
                screened.append({"object": c.object_id, "action": c.action, "reason": reason})
                continue
        if c.action == "haul":
            args = c.parameters
            cargo = unit["cargo"]
            resource, quantity = args.get("resource"), args.get("amount", 1)
            room = view["unit_capacities"][unit["kind"]] - sum(cargo.values())
            if any(k != resource and n for k, n in cargo.items()):
                room = 0
            if args.get("already_loaded") and isinstance(resource, str):
                room = cargo.get(resource, 0)
            if not isinstance(quantity, int) or quantity > room:
                screened.append({"object": c.object_id, "action": c.action, "reason": "cargo_capacity"})
                continue
            sites = []
            if not args.get("already_loaded"):
                sites.append(args.get("source", unit["node"]))
            if not args.get("recipient"):
                sites.append(args.get("target"))
            if any(isinstance(site, str) and view["nodes"].get(site, {}).get("stock_available") is False
                   for site in sites):
                screened.append({"object": c.object_id, "action": c.action, "reason": "stock_unavailable"})
                continue
            if missing_pickup(view, unit, args):
                screened.append({"object": c.object_id, "action": c.action, "reason": "no_stock_or_producer"})
                continue
            if args.get("source") == args.get("target") and not args.get("project"):
                screened.append({"object": c.object_id, "action": c.action, "reason": "invalid_haul_route"})
                continue
        valid.append(c)
    return valid


def protect_mandate(commands: list[Command], view: dict, path: str, screened: list[dict]) -> list[Command]:
    """Keep the promised circuit intact and stagger simultaneous project loads."""
    leads = [c for c in commands if c.action == "haul" and c.parameters.get("joint")
             and c.parameters.get("build_after_funding")]
    departures = set()
    for c in commands:
        if c.action == "build" and c.parameters.get("joint") and isinstance(c.parameters.get("project"), str):
            info = view["projects"].get(c.parameters["project"], {}).get("joint", {})
            if info.get("worker") == c.object_id and info.get("route"):
                departures.add(info["route"][0])
    kept = []
    for c in commands:
        reason = ""
        args = c.parameters
        unit = view["units"].get(c.object_id, {})
        job = unit.get("job") or {}
        old = job.get("details", {})
        if path in {"commerce", "works"} and c.action == "guard" and isinstance(args.get("target"), str) and any(
            set(view["edges"][edge]["ends"]) == {unit.get("node"), args.get("target")}
            and not view["edges"][edge]["shared"] for edge in departures
        ):
            reason = "crew_needs_first_lane"
        if (not reason and path in {"commerce", "works"} and c.action == "guard"
                and args.get("target") == view.get("valley", {}).get("main_post")
                and view["nodes"][args["target"]]["controller"] != view["faction"]
                and view["valley"]["season_in_edition"] < view["campaign_seasons"]):
            reason = "keep_main_trade_lane_open"
        if path == "works" and c.action == "maintain":
            valley = view["valley"]
            if any(f["edge"] == args.get("edge") and preserve_signature(view, f)
                   for f in valley["works"]["facilities"]):
                reason = "keep_active_signature"
        if path == "works" and c.action == "haul" and any(
            c is not lead and all(lead.parameters.get(k) == args.get(k) for k in ("project", "source", "target"))
            for lead in leads
        ):
            reason = "stagger_joint_shipment"
        if (path == "defense" and c.action == "haul" and unit.get("kind") == "wagon"
                and job.get("kind") == "haul" and old.get("repeat") and old.get("recipient")
                and old.get("resource") == "grain" and not unit.get("held_since")
                and unit.get("blocked_reason") in {"", "busy", "awaiting_recipient", "awaiting_stock"}):
            post = job["target"]
            guard = view["units"].get(old["recipient"], {})
            stationed = guard.get("stance") == "guard" and guard.get("node") == post and not guard.get("leg")
            if stationed and args.get("recipient") == old["recipient"] and args.get("target") == post:
                reason = "relief_already_assigned"
            elif stationed and post == view["valley"]["main_post"]:
                reason = "preserve_main_supply"
        if reason:
            screened.append({"object": c.object_id, "action": c.action, "reason": reason})
        else:
            kept.append(c)
    return kept
