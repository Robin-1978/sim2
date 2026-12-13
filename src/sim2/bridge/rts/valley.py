"""Faction choices for the three-season valley campaign, over a scoped snapshot."""

from __future__ import annotations

from collections import Counter
from typing import Callable

from .engineering import project_orders
from .strategy import MANDATE_SECONDS, missing_pickup, preserve_signature, renewal_window, signed_guests


def valley_goal(view: dict) -> str:
    valley = view["valley"]
    own = view["factions"][view["faction"]]
    facilities = valley["works"]["facilities"]
    side = view["faction"]
    standing = valley["standings"][side]
    chasing = (valley["season_in_edition"] > 1 and not standing["seasons"]
               and any(row["seasons"] for row in valley["standings"].values()))
    if chasing:
        post = valley["main_post"]
        guard = any(u["faction"] == side and u["kind"] == "guard" and u["stance"] == "guard" and u["node"] == post
                    for u in view["units"].values())
        if (guard and view["nodes"][post]["controller"] == side
                and ("post_plan" not in valley or valley["post_plan"]["secondary"])):
            return "defense"
        can_repair = any(f["worn"] and view["stocks"][f["site"]].get("wood", 0) >= f["remaining_wood"]
                         for f in facilities)
        if can_repair and len({s for e in view["books"][-1].get("works_result", {}).get("usage", {}).values()
                               for s in e if s != side}) >= 2:
            return "works"
    if any(f["steward"] == view["faction"] for f in facilities):
        previous = view["books"][-1] if view["books"] else {}
        uses = previous.get("works_result", {}).get("usage", {})
        outside = {side for by_side in uses.values() for side in by_side if side != view["faction"]}
        partners = {p["guest"] for p in valley.get("compacts", {}).get("records", {}).values()
                    if p["sponsor"] == side and p["state"] == "signed"}
        if previous and len(outside | partners) < 2 and not any(f["worn"] for f in facilities):
            return "commerce"
        return "works"
    if own["policy"] == "engineering" and any(
            p["state"] in {"approved", "building"} for p in view["projects"].values()):
        return "works"
    if own["policy"] == "cooperation":
        main = valley["main_post"]
        if "post_plan" in valley:
            plan = valley["post_plan"]
            travel = plan["main_from_home_seconds"]
            nearby = travel is not None and travel <= plan["max_home_march_seconds"] and bool(plan["secondary"])
            # The home march budget applies to a new deployment. A staffed
            # pair with a running supply line need not march from home again.
            if not nearby and plan["secondary"] and travel is not None:
                own_units = [u for u in view["units"].values() if u["faction"] == side]
                posts = {u["node"]: u["id"] for u in own_units if u["kind"] == "guard"
                         and u["stance"] == "guard" and not u["leg"]}
                nearby = main in posts and plan["secondary"] in posts and any(
                    (u["job"] or {}).get("details", {}).get("recipient") == posts[main]
                    and u["job"]["details"].get("repeat") for u in own_units)
        else:
            nearby = any({own["home"], main} == set(edge["ends"]) and edge["open"] and edge["seconds"] <= 180
                         for edge in view["edges"].values())
        if nearby or valley["defense"][view["faction"]]["qualified"]:
            return "defense"
    return "commerce"


def valley_freight_plan(view: dict, wagon: dict, town: str, initial: dict,
                       preview: Callable, max_fee: int) -> dict:
    gates = [edge for edge, road in view["edges"].items() if town in road["ends"] and road["open"]]
    quotes = [preview(wagon["id"], town, True, edge, "") for edge in gates]
    usable = [q for q in quotes if q["reachable"] and q["finish"] <= q["deadline"]
              and q["return_arrives"] is not None and q["fee_wood"] <= max_fee]
    if not usable:
        return initial
    # Prefer keeping a second entrance in active use. Last season's traffic
    # matters less after inspections and repairs than our own current deliveries.
    last_book = view["books"][-1] if view["books"] else {}
    previous = last_book.get("works_result", {}).get("usage", {})
    delivered: Counter[str] = Counter()
    for order in view["orders"].values():
        if order["season"] == view["season"] and order["state"] == "delivered":
            paths = order.get("operating_routes", [])
            if len(paths) == 1 and paths[0]["edges"]:
                delivered[paths[0]["edges"][-1]] += 1

    compacts = view.get("valley", {}).get("compacts", {})
    promised = set()
    for pact in compacts.get("records", {}).values():
        if (pact["state"] != "signed" or pact["guest"] != view["faction"]
                or view["season"] in pact["fulfilled"]):
            continue
        for road in view["valley"]["works"]["facilities"]:
            if road["edge"] != pact["edge"]:
                continue
            # During the opening inspection a trip can start before the
            # signature is enabled. Actual entry still determines credit.
            if road["eligible"] or (road["open"] and road["steward"] == pact.get("sponsor")
                                    and road["version"] == pact.get("signature")
                                    and view["world_second"] - view["season_began"] <= road["inspection_seconds"]):
                promised.add(road["edge"])

    def rank(quote: dict) -> tuple[bool, int, int]:
        edge = quote["route"][-1] if quote["route"] else ""
        past_uses = sum(previous.get(edge, {}).values())
        return (edge not in promised, quote["return_arrives"] + 30 * past_uses + 70 * delivered[edge],
                quote["finish"])

    return min(usable, key=rank)


class ValleyOrders:
    def __init__(self, view: dict):
        self.view = view
        self.faction, self.valley = view["faction"], view["valley"]
        self.home = view["factions"][self.faction]["home"]
        self.goal = view.get("strategic_path") or valley_goal(view)
        self.own = sorted((u for u in view["units"].values() if u["faction"] == self.faction), key=lambda u: u["id"])
        self.workers = [u for u in self.own if u["kind"] == "worker"]
        self.wagons = [u for u in self.own if u["kind"] == "wagon"]
        self.guards = [u for u in self.own if u["kind"] == "guard"]
        self.result: dict[str, dict] = {}

    def send(self, unit: dict, action: str, **params) -> None:
        if unit["id"] in self.result:
            return
        job = unit.get("replacement") or unit.get("job") or {}
        self.result[unit["id"]] = {"action": action, "object_id": unit["id"], "parameters": params,
                                   "if_version": unit.get("version"), "replaces": job.get("command_id", "")}

    def free(self, unit: dict, *, producer: bool = False) -> bool:
        wagon = self.view["units"].get(unit.get("escort"))
        return (unit["id"] not in self.result and not unit["leg"] and not unit["replacement"] and not unit["dispatch"]
                and not (wagon and (wagon["job"] or wagon["leg"]))
                and (not unit["job"] or producer and unit["job"]["kind"] == "collect"))

    def available_for_works(self, unit: dict) -> bool:
        if self.free(unit, producer=True):
            return True
        job = unit.get("job") or {}
        return (self.view.get("strategic_path") == "works" and unit["id"] not in self.result
                and not (unit["leg"] or unit["replacement"] or unit["cargo"])
                and job.get("kind") == "haul" and unit.get("blocked_reason") == "awaiting_stock"
                and not job["details"].get("recipient") and missing_pickup(self.view, unit, job["details"]))

    def secondary_post(self) -> str:
        if "post_plan" in self.valley:
            return self.valley["post_plan"]["secondary"]
        posts = self.valley["defense"][self.faction]["pairs"]
        enemies = {u["node"] for u in self.view["units"].values()
                   if u["faction"] != self.faction and u["kind"] == "guard" and u.get("stance") == "guard"}
        # An established second post saves another capture and keeps any existing segment.
        def rank(node: str) -> tuple:
            times = [road["seconds"] for road in self.view["edges"].values() if set(road["ends"]) == {self.home, node}]
            return (node in enemies, -posts[node]["seconds"],
                    not any(g["node"] == node or (g["job"] or {}).get("target") == node for g in self.guards),
                    min(times, default=10000), node)
        return min(posts, key=rank)

    def compact_trip(self) -> None:
        """Release only a spare wagon for one contract, retaining the main post circuit."""
        trips = self.valley.get("compacts", {}).get("trips", [])
        if not trips:
            return
        main = self.valley["main_post"]
        defense = self.valley["defense"][self.faction]
        if self.goal == "defense":
            if len(self.wagons) < 2:
                return
            # After a lost season, use a break in the hold timer to earn the harvest
            # bonus. Never break an accumulating pair or the main supply circuit.
            if not defense["qualified"]:
                books = self.view["books"]
                if (self.view.get("strategic_path") != "defense" or not books
                        or self.faction in books[-1]["honors"].values()
                        or any(pair["seconds"] for pair in defense["pairs"].values())
                        or self.view["stocks"][self.home].get("grain", 0) < 6
                        or len(self.guards) < 2 or not all(w["job"] for w in self.wagons)):
                    return
            if not any((w.get("job") or {}).get("target") == main
                       and w["job"]["details"].get("recipient") and w["job"]["details"].get("repeat")
                       and (defense["holds_main"] or w["cargo"].get("grain"))
                       for w in self.wagons):
                return
        for trip in sorted(trips, key=lambda row: row["return_arrives"]):
            wagon = self.view["units"][trip["unit"]]
            job = wagon["job"] or {}
            if job and (self.goal != "defense" or job["target"] == main):
                continue
            if trip["shortfall"] and (job or not any((w["job"] or {}).get("kind") == "collect"
                    and w["job"]["details"].get("resource") == "grain" for w in self.workers)):
                continue
            self.send(wagon, "dispatch", **trip["parameters"])
            break

    def reinforce_final_post(self, main: str) -> None:
        """Keep a reserve for a late challenge when the campaign is still tied."""
        view = self.view
        if (self.valley["season_in_edition"] != view["campaign_seasons"]
                or not self.valley["defense"][self.faction]["qualified"]):
            return
        table = self.valley["standings"]
        score = table[self.faction]["seasons"]
        if not any(side != self.faction and row["seasons"] == score for side, row in table.items()):
            return
        march = self.valley.get("post_plan", {}).get("main_from_home_seconds")
        if "post_plan" not in self.valley:
            march = min((edge["seconds"] for edge in view["edges"].values()
                         if edge["open"] and set(edge["ends"]) == {self.home, main}), default=None)
        if march is None:
            return
        spec = view["guard_recruitment"]
        left = view["season_end"] - view["world_second"]
        stock = view["stocks"][self.home]
        if len(self.guards) >= 3:
            reserve = self.guards[2]
            if (self.free(reserve) and reserve["node"] == self.home and stock.get("grain", 0) >= 4
                    and march < left <= march + 180):
                self.send(reserve, "guard", target=main)
            return
        eta = march + spec["seconds"]
        if (len(self.guards) != 2 or spec["limit"] < 3 or not eta < left <= eta + 600
                or any((w["job"] or {}).get("kind") == "train" for w in self.workers)
                or stock.get("grain", 0) < spec["cost"].get("grain", 0) + 4
                or self.view["nodes"][main].get("contested")):
            return
        crew = next((w for w in self.workers if self.free(w, producer=True) and w["node"] == self.home), None)
        if crew:
            wood = spec["cost"].get("wood", 0)
            if stock.get("wood", 0) < wood:
                if not any((w["job"] or {}).get("details", {}).get("resource") == "wood" for w in self.workers):
                    self.send(crew, "collect", resource="wood", target=self.home, repeat=True, until_stock=wood)
            elif left <= eta + 360:
                self.send(crew, "train", kind="guard", rally=main)

    def defend(self) -> None:
        main = self.valley["main_post"]
        secondary = self.secondary_post()
        posts = [main, secondary] if secondary else [main]
        crew = next((u for u in self.workers if self.free(u, producer=True) and u["node"] == self.home), None)
        if crew:
            orders = crew.get("camp_orders", {}).get("recommendations", {})
            if "staff_defense" in orders:
                if draft := crew["camp_orders"]["drafts"].get("staff_defense"):
                    self.send(crew, draft["action"], **draft["parameters"])
            elif (len(self.guards) < 2 and not any((u["job"] or {}).get("kind") == "train" for u in self.workers)
                  and self.view["stocks"][self.home].get("wood", 0) >= 2 and self.view["stocks"][self.home].get("grain", 0) >= 2):
                self.send(crew, "train", kind="guard")
        # Keep an established garrison and its supply circuit when the posts swap roles.
        self.guards[:2] = sorted(self.guards[:2], key=lambda g: not (
            g["node"] == main and g["stance"] == "guard" or (g["job"] or {}).get("target") == main))
        for reserve in self.guards[2:]:
            if (self.valley["season_in_edition"] != self.view["campaign_seasons"] and self.free(reserve)
                    and reserve["node"] != self.home and not reserve["hungry"]):
                self.send(reserve, "move", target=self.home)
        for guard, post in zip(self.guards, posts):
            if self.free(guard) and (guard["node"] != post or guard["stance"] != "guard"):
                self.send(guard, "guard", target=post)
        # A single worker can bridge the second post's first missed meal. Do not
        # divert the only producer unless the home can still feed the main circuit.
        if self.view.get("strategic_path") == "defense" and len(posts) == 2 and len(self.guards) >= 2:
            guard = self.guards[1]
            shortage = (guard.get("supply") or {}).get("shortage_at")
            covered = any((u.get("job") or {}).get("details", {}).get("recipient") == guard["id"]
                          for u in self.own)
            if (crew and shortage is not None and shortage <= self.view["world_second"] + 420
                    and not covered and not crew["cargo"] and self.view["stocks"][self.home].get("grain", 0) >= 3
                    and len(self.wagons) < 2 and not any(self.free(w) for w in self.wagons)
                    and (guard["node"] == secondary or (guard["job"] or {}).get("target") == secondary)):
                self.send(crew, "haul", source=self.home, target=secondary, resource="grain", amount=1,
                          recipient=guard["id"], return_node=self.home)
        if len(self.guards) >= 2 and len(self.wagons) < 2 and self.view["stocks"][self.home].get("wood", 0) < 3:
            if not any((w["job"] or {}).get("details", {}).get("resource") == "wood" for w in self.workers):
                crew = next((w for w in self.workers if self.free(w, producer=True)), None)
                if crew:
                    self.send(crew, "collect", resource="wood", target=self.home, repeat=True, until_stock=3)
        elif len(self.guards) >= 2 and len(self.wagons) < 2 and self.view["stocks"][self.home].get("grain", 0) >= 1:
            crew = next((u for u in self.workers if self.free(u, producer=True) and u["node"] == self.home), None)
            if crew:
                self.send(crew, "train", kind="wagon")
        self.compact_trip()
        self.reinforce_final_post(main)
        # Slow circuits can drift past the last meal even with an assigned wagon.
        left = self.view["season_end"] - self.view["world_second"]
        if (len(self.wagons) >= 2 and len(self.guards) >= 2 and left <= 480
                and (len(self.guards) == 2 or self.valley["season_in_edition"] < self.view["campaign_seasons"])
                and self.valley["defense"][self.faction]["qualified"]
                and self.view["stocks"][self.home].get("grain", 0) >= 5):
            guard = self.guards[0]
            shortage = (guard.get("supply") or {}).get("shortage_at")
            if (guard["node"] == main and shortage and shortage <= self.view["season_end"]
                    and not any((u["job"] or {}).get("details", {}).get("recipient") == guard["id"]
                                for u in self.workers)):
                relief = next((w for w in self.workers if self.free(w, producer=True)
                               and w["node"] == self.home and not w["cargo"]), None)
                if relief:
                    self.send(relief, "haul", source=self.home, target=main, resource="grain", amount=1,
                              recipient=guard["id"], return_node=self.home)
        # Leaving a two-load circuit on each post lets a wagon wait on site for room after the next meal.
        for guard, post in zip(self.guards, posts):
            assigned = next((u for u in self.wagons + self.workers if (u["job"] or {}).get("details", {}).get("recipient") == guard["id"]), None)
            if assigned and (assigned["job"]["target"] == post or assigned["leg"] or assigned["replacement"]):
                continue
            carrier = assigned or next((u for u in self.wagons if self.free(u) and not u["cargo"].get("wood")), None)
            if not carrier:
                continue
            loaded = carrier["cargo"].get("grain", 0)
            grain = self.view["stocks"][self.home].get("grain", 0)
            if not loaded and not grain:
                continue
            # The first pickup size persists for every round. A short home stock
            # must not permanently halve throughput on a long route.
            batch = min(self.view["unit_capacities"][carrier["kind"]], self.view["unit_capacities"]["guard"])
            producing = any((u["job"] or {}).get("details", {}).get("resource") == "grain"
                            and u["job"]["kind"] == "collect" for u in self.workers)
            if not producing and not any(self.free(w, producer=True) for w in self.workers):
                batch = min(batch, grain)
            self.send(carrier, "haul", source=self.home, target=post, resource="grain",
                 amount=loaded or batch, recipient=guard["id"], repeat=True, return_node=self.home,
                 already_loaded=bool(loaded))

    def build_and_maintain(self, keep_grain: bool = False) -> None:
        facilities = self.valley["works"]["facilities"]
        for wagon in self.wagons:
            if wagon["node"] == self.home and self.free(wagon) and wagon["cargo"] and (
                    wagon["cargo"].get("wood") or not keep_grain):
                resource, amount = next(iter(wagon["cargo"].items()))
                self.send(wagon, "unload", resource=resource, amount=amount)

        def priority(road: dict) -> tuple:
            return (road["steward"] != self.faction, -len(signed_guests(self.valley, road)), road["edge"])

        for facility in sorted(facilities, key=priority):
            if any((w.get("job") or {}).get("details", {}).get("edge") == facility["edge"]
                   and w["job"]["kind"] in {"inspect", "maintain"} for w in self.workers):
                continue
            if not facility["open"] or facility["crew"] or not (
                    facility["worn"] or facility["steward"] == self.faction and not facility["eligible"]):
                continue
            # Only the continuous commander needs to wait for the next
            # diplomatic decision. Local commanders can invite every turn.
            if preserve_signature(self.view, facility, wait_for_review=self.view.get("strategic_path") == "works"):
                continue
            crew = next((w for w in self.workers if self.available_for_works(w)), None)
            if crew:
                site = facility["site"]
                needs_wood = facility["remaining_wood"]
                site_wood = self.view["stocks"][site].get("wood", 0)
                if facility["worn"] and site_wood < needs_wood:
                    carrier = next((u for u in self.wagons if self.free(u) and not u["cargo"]), None)
                    if (carrier and not any((u["job"] or {}).get("target") == site for u in self.wagons)
                            and self.view["stocks"][self.home].get("wood", 0) >= needs_wood - site_wood
                            and self.view["nodes"][site]["stock_available"]):
                        self.send(carrier, "haul", source=self.home, target=site, resource="wood",
                                  amount=needs_wood - site_wood, return_node=self.home)
                    if facility["steward"] != self.faction or facility["eligible"]:
                        continue
                action = "maintain" if facility["worn"] and site_wood >= needs_wood else "inspect"
                self.send(crew, action, edge=facility["edge"])

        for project in sorted(project_orders(self.view, []).values(), key=lambda p: (p["survey_required"], p["remaining_work_seconds"])):
            drafts = sorted(project["drafts"], key=lambda d: (d["action"] == "haul",
                            project["delivery_seconds"].get(d["object_id"], 0)))
            remaining = project["unfunded_wood"] - sum(s["wood"] for s in project["wood_in_transit"])
            for draft in drafts:
                key, action, params = draft["object_id"], draft["action"], draft["parameters"]
                if key in self.result:
                    continue
                if action == "invest":
                    remaining -= params["wood"]
                    self.result[key] = {**draft, "if_version": None, "replaces": ""}
                    continue
                unit = self.view["units"][key]
                if not self.available_for_works(unit):
                    continue
                if action == "haul":
                    if remaining <= 0:
                        continue
                    params = {**params, "amount": min(remaining, params["amount"])}
                    remaining -= params["amount"]
                self.send(unit, action, **params)

    def escort_shortcut(self) -> bool:
        endpoints = {self.home, self.view["market"]["node"]}
        return any(edge.get("wagon_escort") and edge["open"] and set(edge["ends"]) == endpoints
                   for edge in self.view["edges"].values())

    def trade_window(self) -> int | None:
        """Return the last acceptable claim second, or leave freight to the guests."""
        stage = self.valley["season_in_edition"]
        table = self.valley["standings"]
        ours = table[self.faction]
        remaining = self.view["campaign_seasons"] - stage + 1
        if stage < 2 or ours["needed"] > remaining or not any(
                s != self.faction and row["seasons"] >= ours["seasons"] for s, row in table.items()):
            return None
        facilities = [f for f in self.valley["works"]["facilities"]
                      if f["steward"] == self.faction and f["open"]]
        roads = [f for f in facilities if len(signed_guests(self.valley, f)) >= 2]
        # A separate freight lane can serve the market while the last two
        # customers consider renewal. Never book their use as earned.
        separate = self.escort_shortcut()
        renewing = separate and any(renewal_window(self.view, f) for f in facilities)
        if not renewing and not roads:
            return None
        if remaining > 1 and not (separate and (
                ours["needed"] == remaining or any(f["beneficiaries"] for f in roads))):
            return None
        now = self.view["world_second"]
        cutoff = min(now + MANDATE_SECONDS, self.view["season_end"] - 1)
        orders = [o for o in self.view["orders"].values() if o["season"] == self.view["season"]]
        sold = sum(o["faction"] == self.faction and o["state"] == "delivered" for o in orders)
        if not sold:
            return cutoff
        # Protect the missing customer's last chance. A claimed order can
        # inform scheduling but never counts as a settled benefit.
        carrying = {o["faction"] for o in orders if o["state"] == "claimed"}
        if any(set(signed_guests(self.valley, f)) <= set(f["beneficiaries"]) | carrying for f in roads):
            return cutoff
        # A trailing commander may bid early on a separate lane, leaving
        # two full review windows for the partner who has not yet booked.
        early = self.view["season_end"] - 2 * MANDATE_SECONDS - 1
        if (self.view.get("strategic_path") == "works" and separate and sold == 1 and now < early
                and any(r["seasons"] > ours["seasons"] for r in table.values())
                and any(f["beneficiaries"] for f in roads)):
            return min(cutoff, early)
        return None

    def compete_for_trade(self, until: int) -> None:
        """Use only freight left idle by the construction and inspection orders."""
        now = self.view["world_second"]
        if (self.view["stocks"][self.home].get("grain", 0) < 4
                or self.view["season_end"] - now <= self.view["stable_route_seconds"]
                or any(w["dispatch"] or w.get("order_id") for w in self.wagons)):
            return
        for wagon in sorted(self.wagons, key=lambda w: (w["node"] != self.home, bool(w["cargo"].get("wood")))):
            if not self.free(wagon) or wagon.get("held_since") is not None:
                continue
            if wagon["node"] != self.home:
                # Joint funding may finish while a shipment is still on
                # the road. Bring surplus timber back for unloading.
                self.send(wagon, "move", target=self.home)
                return
            if wagon["cargo"].get("wood"):
                continue
            if self.escort_shortcut() and not any(g["escort"] == wagon["id"] for g in self.guards):
                guard = next((g for g in self.guards if g["node"] == self.home and self.free(g)
                              and not g["escort"] and not g["hungry"] and g["stance"] == "idle"), None)
                if guard:
                    self.send(guard, "escort", wagon=wagon["id"])
            self.send(wagon, "dispatch", source=self.home, return_node=self.home, max_fee=0, min_grain=2,
                      wait_until=until)
            return

    def prepare_inspection(self) -> set[str]:
        # After the final feasible cargo trip, leave a crew at the busiest signed site.
        if self.goal != "works" or self.view["season_end"] - self.view["world_second"] > 360:
            return set()
        facilities = [f for f in self.valley["works"]["facilities"] if f["steward"] == self.faction and f["open"]]
        if not facilities:
            return set()
        site = max(facilities, key=lambda f: sum(f["beneficiaries"].values()))["site"]
        for wagon in self.wagons:
            if self.free(wagon) and wagon["node"] != self.home and wagon.get("held_since") is None:
                self.send(wagon, "move", target=self.home)
        for worker in sorted(self.workers, key=lambda w: w["node"] != site):
            if self.free(worker, producer=True):
                if worker["node"] != site:
                    self.send(worker, "move", target=site)
                return {worker["id"]}
        return set()

    def add_wagon(self) -> None:
        # Real rounds can sustain a second wagon when the first has a long return trip.
        stock = self.view["stocks"][self.home]
        crew = next((u for u in self.workers if self.free(u, producer=True) and u["node"] == self.home), None)
        if crew and "camp_orders" in crew:
            if draft := crew["camp_orders"]["drafts"].get("expand_convoy"):
                self.send(crew, draft["action"], **draft["parameters"])
            return
        if crew and len(self.wagons) == 1 and stock.get("wood", 0) >= 3 and stock.get("grain", 0) >= 3:
            self.send(crew, "train", kind="wagon")

    def contest_deciding_post(self) -> None:
        view, valley = self.view, self.valley
        if valley["season_in_edition"] != view["campaign_seasons"]:
            return
        main = valley["main_post"]
        holder = view["nodes"][main]["controller"]
        if not holder or holder == self.faction or not valley["defense"][holder]["qualified"]:
            return
        ours, theirs = valley["standings"][self.faction], valley["standings"][holder]
        new_rank = ours["seasons"] + 1, ours["honors"] + 1
        before = theirs["seasons"], theirs["honors"]
        after = theirs["seasons"] + 1, theirs["honors"] + 1
        if ours["needed"] > 1 or not before < new_rank <= after:
            return
        sales = [o for o in view["orders"].values() if o["season"] == view["season"] and o["state"] == "delivered"]
        totals = Counter(o["faction"] for o in sales)
        own_sales = totals[self.faction]
        if own_sales < view["min_deliveries"] or own_sales < max(totals.values(), default=0):
            return
        # Equal points go to the earlier last delivery. A late equalizer
        # is no reason to spend the reserve on a challenge we cannot win.
        last = max(o["delivered"] for o in sales if o["faction"] == self.faction)
        if any(side != self.faction and amount == own_sales and
               max(o["delivered"] for o in sales if o["faction"] == side) <= last
               for side, amount in totals.items()):
            return
        # Preserve an existing qualifying business route while challenging the post.
        cutoff = view["season_end"] - view["stable_route_seconds"]
        if not any(path["open_since"] is not None and path["open_since"] <= cutoff
                   and all(view["edges"][edge]["gate"] != main for edge in path["edges"])
                   for o in sales if o["faction"] == self.faction and o["delivered"] <= cutoff
                   for path in o["operating_routes"]):
            return
        left = view["season_end"] - view["world_second"]
        if view["stocks"][self.home].get("grain", 0) < 2 or not any(
                road["open"] and set(road["ends"]) == {main, self.home}
                and road["seconds"] + 1 < left <= road["seconds"] + 90 for road in view["edges"].values()):
            return
        guard = next((u for u in self.guards if u["node"] == self.home and self.free(u)), None)
        if guard:
            self.send(guard, "guard", target=main)

    def compile(self, commerce: list[dict]) -> list[dict]:
        if self.goal == "defense":
            self.defend()
        elif self.goal == "works":
            trade = self.trade_window()
            self.build_and_maintain(keep_grain=trade is not None)
            if trade is not None:
                self.compete_for_trade(trade)
        else:
            if self.view.get("strategic_path") == "commerce":
                # A trader can renew a signed road with a crew while wagons keep moving.
                for road in self.valley["works"]["facilities"]:
                    if road["steward"] == self.faction and road["open"] and not road["eligible"]:
                        workers = [w for w in self.workers if self.free(w, producer=True)]
                        if workers and (self.view["stocks"][self.home].get("grain", 0) >= 4
                                        or any(w["node"] == road["site"] for w in workers)):
                            self.send(min(workers, key=lambda w: w["node"] != road["site"]),
                                      "inspect", edge=road["edge"])
                            break
            if not any(d["action"] == "claim" for d in commerce):
                self.compact_trip()
            self.add_wagon()
            self.contest_deciding_post()
        reserved = self.prepare_inspection()
        for draft in commerce:
            key, action = draft["object_id"], draft["action"]
            if key in self.result or key in reserved:
                continue
            job = self.view["units"].get(key, {}).get("job") or {}
            if job.get("details", {}).get("joint"):
                continue
            if action in {"set_gate", "guard", "retreat"} or key in {u["id"] for u in self.guards}:
                continue
            if self.goal == "commerce" and action in {"offer_assurance", "accept_assurance", "decline_assurance"}:
                self.result[key] = draft
                continue
            if action not in {"claim", "reroute", "resume", "collect", "train", "camp_order", "move", "unload"}:
                continue
            if self.goal != "commerce" and (action in {"claim", "reroute"} or key in {u["id"] for u in self.wagons}):
                continue
            self.result[key] = draft
        for worker in self.workers:
            if worker["id"] in reserved or not self.free(worker):
                continue
            if "camp_orders" in worker:
                if order := worker["camp_orders"]["recommendations"]["idle"]:
                    self.send(worker, "camp_order", order=order)
            elif self.view["stocks"][self.home].get("grain", 0) < 12:
                self.send(worker, "collect", resource="grain", target=self.home, repeat=True, until_stock=12)
        return list(self.result.values())


def valley_commands(view: dict, commerce: list[dict]) -> list[dict]:
    return ValleyOrders(view).compile(commerce)
