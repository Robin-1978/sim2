"""Repeatable commander policies over the same information visible to a player."""

from __future__ import annotations

from typing import Callable

from .valley import valley_commands, valley_freight_plan


MAX_FREIGHT_FEE = 2
CAMP_GRAIN_TARGET = 10


class RulesCommander:
    def propose(self, view: dict, preview: Callable[[str, str, bool, str, str], dict]) -> list[dict]:
        faction = view["faction"]
        definition = view["factions"][faction]
        policy, home, preferred = definition["policy"], definition["home"], definition["preferred_gate"]
        units = [unit for unit in view["units"].values() if unit["faction"] == faction]
        workers = [unit for unit in units if unit["kind"] == "worker"]
        wagons = [unit for unit in units if unit["kind"] == "wagon"]
        guards = [unit for unit in units if unit["kind"] == "guard"]
        projects = list(view["projects"].values())
        now, end = view["world_second"], view["season_end"]
        result: list[dict] = []
        used: set[str] = set()

        def send(action: str, unit: dict | None = None, object_id: str = "",
                 version: int | None = None, **parameters: object) -> None:
            id_ = unit["id"] if unit else object_id
            if id_ in used:
                return
            used.add(id_)
            result.append({
                "action": action, "object_id": id_, "parameters": parameters,
                "if_version": unit["version"] if unit else version,
                "replaces": ((unit.get("replacement") or unit.get("job") or {}).get("command_id", "")
                             if unit else ""),
            })

        def idle(unit: dict) -> bool:
            return not unit["leg"] and not unit["job"] and not unit["replacement"] and unit["id"] not in used

        def stock(node: str, resource: str) -> int:
            return view["stocks"][node].get(resource, 0)

        def project_workers() -> list[dict]:
            return [u for u in workers if not u["leg"] and u["id"] not in used
                    and (not u["job"] or u["job"]["kind"] == "collect")]

        for command in self.assurance_choices(view):
            send(command["action"], object_id=command["object_id"],
                 version=command.get("if_version"), **command["parameters"])

        for worker in workers:
            if worker["leg"] or worker["replacement"] or not worker["cargo"]:
                continue
            job = worker["job"]
            if job:
                recipient = view["units"].get(job["details"].get("recipient", ""), {})
                if (worker["blocked_reason"] != "awaiting_recipient" or
                        recipient.get("node") == worker["node"] and recipient.get("stance") != "retreat" or
                        now - worker["blocked_since"] < 60):
                    continue
            resource, amount = next(iter(worker["cargo"].items()))
            if worker["node"] == home:
                send("unload", worker, resource=resource, amount=amount)
            else:
                send("haul", worker, source=worker["node"], target=home, resource=resource,
                     amount=amount, already_loaded=True)

        for agreement in view["permits"].values():
            if (agreement["state"] == "offered" and agreement["proposed_by"] != faction
                    and agreement["fee"] <= 2 and view["nodes"][agreement["node"]]["controller"] == agreement["seller"]
                    and stock(agreement["node"], "wood") >= (
                        agreement["deposit"] if agreement["seller"] == faction else agreement["fee"])):
                send("accept_permit", object_id=agreement["id"], version=agreement["version"])

        active_order = any(o["state"] == "claimed" and o["faction"] == faction for o in view["orders"].values())
        town = view["market"]["node"]
        freight: dict | None = None
        if not active_order and now >= view["control"][faction]["order_cooldown"]:
            offers = [order for order in view["orders"].values() if order["state"] == "open"
                      and (order["exclusive_until"] <= now or order["exclusive_for"] == faction)]
            options = []
            if len(offers) > 1 and view.get("valley") and policy == "cooperation":
                # Leave the oldest public job to the competitor when another
                # shipment is immediately available on the same terms.
                offers.sort(key=lambda o: (o["exclusive_for"] == faction, o["issued"], o["id"]), reverse=True)
            if offers:
                for wagon in wagons:
                    if not idle(wagon) or wagon["cargo"].get("wood") or (
                            wagon["cargo"].get("grain", 0) + stock(wagon["node"], "grain") < offers[0]["food"]):
                        continue
                    plan = preview(wagon["id"], town, True, "", "")
                    if plan["reachable"] and plan["finish"] <= plan["deadline"]:
                        options.append((plan["finish"], wagon["id"], wagon, plan))
            fastest = min((row[0] for row in options), default=None)
            # A persistent escort shifts freight away from public facilities.
            # Preserve the valley rule policies for works and paired posts.
            convoy = None
            if not view.get("valley"):
                convoy = min((row for row in view.get("convoy_quotes", [])
                              if offers and row["order"] == offers[0]["id"] and row["fee_wood"] <= MAX_FREIGHT_FEE),
                             key=lambda row: (row["finish"], row["return_arrives"]), default=None)
            if convoy and (fastest is None or convoy["finish"] + view["guard_recruitment"]["pressure_seconds"] <= fastest):
                freight = view["units"][convoy["wagon"]]
                send("claim", freight, **convoy["draft"]["parameters"])
                used.add(convoy["guard"])
            elif options:
                _, _, freight, plan = min(options)
                earlier = {edge for book in view["books"] for edge in book["standings"][faction]["entrances"]}
                commissioning = {edge for project in projects if project["survey_node"] and
                                 (project["state"] == "open" or policy == "cooperation" and project["state"] == "adopted")
                                 for edge in project["built_edges"]}
                if commissioning or earlier and len(earlier) < view["distinct_exits_to_win"]:
                    innovative = [preview(freight["id"], town, True, edge, "") for edge, data in view["edges"].items()
                                  if town in data["ends"] and data["open"]
                                  and (edge in commissioning or earlier and edge not in earlier)]
                    candidates = [entry for entry in innovative if entry["reachable"]
                                  and entry["finish"] <= min(entry["deadline"], plan["finish"] + 240)]
                    if candidates:
                        plan = min(candidates, key=lambda entry: entry["finish"])
                if view.get("valley"):
                    plan = valley_freight_plan(view, freight, town, plan, preview, MAX_FREIGHT_FEE)
                    public_service = {}
                else:
                    public_service = self._adopted_round_trip(view, freight, town, preview)
                if public_service:
                    plan = public_service
                bounty = view["market"].get("diversion", {})
                if bounty.get("state") == "open" and plan["route"] and plan["route"][-1] == bounty["avoid"]:
                    quotes = [preview(freight["id"], town, True, edge, "") for edge in bounty["alternatives"]
                              if view["edges"][edge]["open"]]
                    feasible = [q for q in quotes if q["reachable"] and q["finish"] <= q["deadline"]
                                and q["fee_wood"] <= plan["fee_wood"] and q["return_arrives"] is not None]
                    if feasible:
                        plan = min(feasible, key=lambda q: (q["finish"], q["fee_wood"], q["route"]))
                terms = {"order": offers[0]["id"], "return_node": home, "max_fee": MAX_FREIGHT_FEE,
                         "route": plan["route"]}
                public_return = plan["return_route"] if public_service else self._public_return(
                    view, freight, town, plan, preview,
                )
                if public_return:
                    terms["return_route"] = public_return
                send("claim", freight, **terms)

        targets = []
        if policy == "engineering":
            targets = sorted(projects, key=lambda project: (project["site"] != preferred, project["work_seconds"]))
        elif policy == "cooperation":
            targets = sorted(projects, key=lambda project: (not project["survey_node"], project["site"] != preferred))
        for project in targets:
            if project["state"] not in {"approved", "building"} or project["construction_active"] or now + 240 >= end:
                continue
            site = project["site"]
            if not view["nodes"][site]["stock_available"]:
                continue
            deficit = project["wood"] - sum(project["investment"].values())
            site_wood = stock(site, "wood")
            if (policy == "cooperation" and project["state"] == "approved" and not project["investment"].get(faction)
                    and 0 < site_wood < deficit):
                send("invest", object_id=project["id"], wood=site_wood)
            if project["survey_node"] and not project["surveyed"]:
                ready = project_workers()
                if ready and not any(u["job"] and u["job"]["kind"] == "survey" for u in workers):
                    send("survey", ready[0], project=project["id"])
                continue
            if any(u["job"] and u["job"]["kind"] == "build"
                   and u["job"]["details"]["project"] == project["id"] for u in units):
                busy = True
            else:
                busy = False
            need = deficit - site_wood
            if need > 0:
                arriving_wood = sum(
                    unit["job"]["details"]["amount"] for unit in units if unit["job"]
                    and unit["job"]["kind"] == "haul" and unit["job"]["target"] == site
                    and unit["job"]["details"]["resource"] == "wood"
                    and unit["job"]["details"]["phase"] != "return"
                )
                sources = [node for node in view["stocks"] if node != site and stock(node, "wood") > 0
                           and view["nodes"][node]["stock_available"]]
                carriers = [u for u in wagons if idle(u) and not u["cargo"]]
                if arriving_wood < need and sources and carriers and (policy == "engineering" or need <= 1):
                    source = min(sources, key=lambda node: (-stock(node, "wood"), node != carriers[0]["node"], node))
                    send("haul", carriers[0], source=source, target=site, amount=min(2, need, stock(source, "wood")),
                         resource="wood")
                elif arriving_wood < need and sources and project_workers() and (
                        freight is None or policy == "engineering"):
                    worker = project_workers()[0]
                    if not worker["cargo"] and (stock(home, "grain") >= 5 or worker["node"] != home):
                        source = min(sources, key=lambda node: (node != worker["node"], -stock(node, "wood"), node))
                        send("haul", worker, source=source, target=site, amount=1, resource="wood")
            if not busy and need <= 0 and (ready := project_workers()):
                send("build", min(ready, key=lambda unit: (unit["node"] != site, unit["id"])), project=project["id"])

        staffed_preferred = any(u["node"] == preferred and u["stance"] == "guard" and not u["hungry"] for u in guards)
        endangered = [guard for guard in guards if guard["stance"] == "guard" and not guard["leg"]
                      and not guard["cargo"].get("grain") and guard["next_ration"] is not None
                      and guard["next_ration"] - now <= 300]
        for guard in endangered:
            if any(u["job"] and u["job"]["kind"] == "haul"
                   and u["job"]["details"].get("recipient") == guard["id"] for u in units):
                continue
            workers_available = [worker for worker in project_workers() if not worker["cargo"]]
            if workers_available and stock(home, "grain") > 3:
                send("haul", workers_available[0], source=home, target=guard["node"], return_node=home,
                     resource="grain", amount=1, recipient=guard["id"])
        for guard in guards:
            if guard["leg"] or guard["id"] in used:
                continue
            wagon = view["units"].get(guard.get("escort"))
            if wagon and (wagon["job"] or wagon["leg"]):
                continue
            site = view["nodes"][guard["node"]]
            opposing_hold = site["controller"] and site["controller"] != faction and site["mode"] != "open"
            shared_gate = any(edge["gate"] == guard["node"] and edge["open"] for edge in view["edges"].values())
            if guard["hungry"] and guard["stance"] != "retreat":
                send("retreat", guard)
            elif (policy == "cooperation" and guard["stance"] == "guard" and shared_gate and site["contested"]
                  and site["controller"] != faction and site["advantage_side"] != faction and not opposing_hold):
                send("retreat", guard)
            elif idle(guard) and guard["node"] == home and stock(home, "grain") >= 4 and not staffed_preferred:
                site = view["nodes"][preferred]
                rivals_present = any(unit["kind"] == "guard" and unit["faction"] != faction
                                     and (unit["node"] == preferred or (unit.get("leg") or {}).get("destination") == preferred)
                                     for unit in view["units"].values())
                if policy != "cooperation" or (site["controller"] == faction
                                              or not rivals_present and not site["controller"] and now > 300):
                    send("guard", guard, target=preferred)
                    staffed_preferred = True

        for edge, travel in view["edges"].items():
            gate = travel["gate"]
            if not gate or not travel["open"]:
                continue
            site = view["nodes"][gate]
            if (policy == "trade" and gate == preferred and site["controller"] == faction
                    and site["vacant_since"] is None and not site["contested"]):
                preferred_mode = "restricted" if stock(gate, "wood") >= 1 else "closed"
                if site["mode"] != preferred_mode and site["mode"] == "open":
                    send("set_gate", object_id=edge, mode=preferred_mode)
            if (policy == "cooperation" and site["controller"] and site["controller"] != faction
                    and site["mode"] != "open" and not site["contested"] and stock(gate, "wood") >= 1
                    and not any(agreement["edge"] == edge and agreement["buyer"] == faction
                                and agreement["state"] in {"active", "offered"} for agreement in view["permits"].values())):
                send("offer_permit", object_id=edge, partner=site["controller"], fee=1)
            if policy in {"trade", "cooperation"} and site["controller"] and not site["contested"]:
                is_staffed = faction == site["controller"] and gate == preferred
                needs_fee = faction != site["controller"] and site["mode"] != "open" and policy == "cooperation"
                if ((is_staffed or needs_fee) and stock(gate, "wood") == 0 and stock(home, "wood") >= 2
                        and view["nodes"][gate]["stock_available"] and now + 600 < end
                        and not any(u["job"] and u["job"]["kind"] == "haul"
                                                       and u["job"]["target"] == gate for u in units)
                        and (ready := project_workers()) and not ready[0]["cargo"]):
                    send("haul", ready[0], source=home, target=gate, amount=1, resource="wood")

        for wagon in wagons:
            if wagon["leg"] or wagon["id"] in used:
                continue
            if wagon.get("held_since") is not None:
                send("resume", wagon)
                continue
            if wagon["order_id"] and wagon["blocked_reason"] in {"gate_contested", "permit_required", "permit_budget"}:
                plan = preview(wagon["id"], town, True, "", "")
                deadline = view["orders"][wagon["order_id"]]["deadline"]
                if plan["reachable"] and plan["finish"] <= deadline and plan["route"] != wagon["job"]["route"]:
                    send("reroute", wagon, route=plan["route"])
            elif idle(wagon) and wagon["node"] != home and not wagon["cargo"]:
                send("move", wagon, target=home)

        for worker in workers:
            if not idle(worker):
                continue
            if "camp_orders" in worker:
                if draft := worker["camp_orders"]["drafts"].get("idle"):
                    send(draft["action"], worker, **draft["parameters"])
                continue
            if (worker["node"] == home and len(workers) == 1 and stock(home, "grain") >= 7
                    and stock(home, "wood") >= 2 and 300 <= now - view["season_began"] <= 1200):
                send("train", worker, kind="worker")
            elif stock(home, "grain") < CAMP_GRAIN_TARGET:
                send("collect", worker, target=home, resource="grain", repeat=True, until_stock=CAMP_GRAIN_TARGET)
            elif stock(home, "wood") < 4:
                send("collect", worker, target=home, resource="wood", repeat=True, until_stock=4)
        return valley_commands(view, result) if view.get("valley") else result

    @staticmethod
    def assurance_choices(view: dict) -> list[dict]:
        offers = view.get("assurance", {})
        if not offers.get("enabled"):
            return []
        records = offers["contracts"]
        commands = []
        for action in offers["actions"]:
            if action["action"] != "accept_assurance":
                continue
            contract = records[action["object_id"]]
            wagon = view["units"].get(contract["unit"], {})
            job = wagon.get("job") or {}
            route = job.get("route", [])
            if route or job.get("route_locked"):
                matches = bool(route and route[-1] == contract["edge"])
            else:
                entrances = [edge for edge, data in view["edges"].items()
                             if data["open"] and view["market"]["node"] in data["ends"]]
                matches = entrances == [contract["edge"]]
            if matches:
                commands.append(action)
                break
        # Do not keep soliciting a carrier that declined the same terms.
        tried = {(c["order"], c["edge"], c["project"]) for c in records.values()
                 if c["sponsor"] == view["faction"]}
        if not any(c["state"] == "offered" and c["sponsor"] == view["faction"] for c in records.values()):
            for quote in offers["quotes"]:
                if (quote["order"], quote["edge"], quote["project"]) not in tried:
                    commands.append(quote["command"])
                    break
        return commands

    def _adopted_round_trip(self, view: dict, wagon: dict, town: str,
                            preview: Callable[[str, str, bool, str, str], dict]) -> dict:
        # An adopted public corridor is a reliable circuit only if both directions are usable.
        edges = view["edges"]
        entrances = {edge for project in view["projects"].values()
                     if project["survey_node"] and project["state"] == "adopted"
                     for edge in project["built_edges"]
                     if edges[edge]["open"] and town in edges[edge]["ends"] and not edges[edge]["gate"]}
        quotes = [preview(wagon["id"], town, True, edge, edge) for edge in sorted(entrances)]
        usable = [quote for quote in quotes if quote["reachable"] and quote["return_route"]
                  and quote["finish"] <= quote["deadline"] and quote["fee_wood"] <= MAX_FREIGHT_FEE]
        return min(usable, key=lambda quote: quote["return_arrives"]) if usable else {}

    def _public_return(self, view: dict, wagon: dict, town: str, plan: dict,
                       preview: Callable[[str, str, bool, str, str], dict]) -> list[str]:
        edges, sites = view["edges"], view["nodes"]
        risky = {edge for edge, road in edges.items() if road["gate"]
                 and sites[road["gate"]]["controller"] not in {"", view["faction"]}
                 and sites[road["gate"]]["vacant_since"] is None}
        if plan["return_route"] and risky.isdisjoint(plan["return_route"]):
            return []
        entrance = plan["route"][-1] if plan["route"] else ""
        choices = [preview(wagon["id"], town, True, entrance, edge) for edge, road in edges.items()
                   if town in road["ends"] and road["open"] and edge not in risky]
        feasible = [quote for quote in choices if quote.get("return_arrives") is not None
                    and quote["fee_wood"] <= MAX_FREIGHT_FEE
                    and risky.isdisjoint(quote["return_route"]) and (plan["return_arrives"] is None
                    or quote["return_arrives"] <= plan["return_arrives"] + 120)]
        return min(feasible, key=lambda quote: quote["return_arrives"])["return_route"] if feasible else []
