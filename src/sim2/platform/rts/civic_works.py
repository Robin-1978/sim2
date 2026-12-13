"""Operating rights and physical terminal uses of the valley's market entrances."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .state import Job, MaterialLot, RuleError, Squad, require

if TYPE_CHECKING:
    from .engine import Game


class CivicWorks:
    def __init__(self, game: Game):
        self.game = game
        self.config = game.scenario.valley
        if self.config and "works" not in game.state.valley:
            game.state.valley["works"] = {
                "facilities": {edge: self._initial(edge) for edge in self.config.gate_order},
                "labor": {}, "transit": {}, "tasks": {}, "next_wear": "",
            }

    def _initial(self, edge: str) -> dict:
        spec = self.game.scenario.edges[edge]
        site = self.game.scenario.projects[spec.project].site if spec.project else spec.gate
        return {"edge": edge, "site": site, "project": spec.project or "", "version": 0,
                "steward": "", "enabled": 0, "worn": False, "repair": {}, "signatures": []}

    @property
    def state(self) -> dict:
        return self.game.state.valley["works"]

    def facility_for(self, project: str) -> dict | None:
        for edge, facility in self.state["facilities"].items():
            spec = self.game.scenario.edges[edge]
            if project in (spec.project, spec.widen):
                return facility
        return None

    def labor(self, project: str, faction: str) -> None:
        counts = self.state["labor"].setdefault(project, {})
        counts[faction] = counts.get(faction, 0) + 1

    def _sign(self, facility: dict, labor: dict, wood: dict, cause: int) -> str:
        ranks = {faction: (seconds, wood.get(faction, 0)) for faction, seconds in labor.items()
                 if seconds >= self.config.steward_seconds}
        first = [faction for faction, rank in ranks.items() if rank == max(ranks.values())]
        owner = first[0] if len(first) == 1 else ""
        facility["steward"] = owner
        facility["enabled"] = self.game.state.season if owner else 0
        facility["version"] += 1
        data = {"edge": facility["edge"], "site": facility["site"], "version": facility["version"],
                "project": facility["project"], "steward": owner, "joint": sorted(first) if not owner else [],
                "labor": dict(labor), "wood": dict(wood), "cause": cause}
        receipt = self.game.emit("works.signed", data)
        facility["signatures"].append({**data, "receipt": receipt})
        self.game.compacts.expire()
        return owner

    def completed_project(self, project: str, pieces: list[MaterialLot], receipt: int) -> None:
        facility = self.facility_for(project)
        if facility is None:
            return
        facility["site"] = self.game.scenario.projects[project].site
        facility["project"] = project
        owner = self._sign(facility, self.state["labor"].get(project, {}),
                           self.game.state.projects[project].investment, receipt)
        self.terminal("project", str(receipt), owner, pieces, receipt, exclude=facility["edge"])
        shared = self.state.get("joint_labor", {}).get(project, {})
        if all(shared.get(side, 0) >= 10 for side in self.game.scenario.factions):
            source = self.game.emit("works.cooperation", {"project": project, "labor": dict(shared),
                                                        "opening": receipt, "steward": owner})
            for side in self.game.scenario.factions:
                self.game.state.valley.setdefault("harvest_credits", {}).setdefault(side, []).append(source)

    def entered(self, unit: Squad, edge: str) -> None:
        facility = self.state["facilities"].get(edge)
        if facility:
            season = self.game.state.season
            self.state["transit"][unit.id] = {
                "edge": edge, "season": season, "version": facility["version"],
                "steward": facility["steward"] if facility["enabled"] == season else "",
            }

    def passed(self, unit: Squad) -> dict:
        entry = self.state["transit"].pop(unit.id, None)
        return {"facility_entry": entry} if entry else {}

    def _last_entrance(self, piece: MaterialLot):
        nodes: list[str] = []
        path = []
        for receipt in piece.receipts:
            event = self.game.event(receipt)
            if event.kind != "road.passed":
                continue
            origin, dest = event.data["from"], event.data["to"]
            if not nodes:
                nodes.append(origin)
            if nodes[-1] != origin:
                # A discontinuity cannot substantiate a complete physical route.
                return None
            if dest in nodes:
                index = nodes.index(dest)
                del nodes[index + 1:]
                del path[index:]
            else:
                nodes.append(dest)
                path.append(event)
        return next((event for event in reversed(path) if event.data["edge"] in self.state["facilities"]), None)

    def supply_arrivals(self, guard: Squad, pieces: list[MaterialLot], source: str) -> list[int]:
        """A carrier must unload this food here before the guard eats it here."""
        if guard.leg or not pieces:
            return []
        result = []
        for piece in pieces:
            arrival = 0
            carrier = ""
            delivered = False
            for number in piece.receipts:
                event = self.game.event(number)
                if event.season != self.game.state.season:
                    continue
                data = event.data
                if event.kind == "road.passed":
                    carrier = data["unit"]
                    mover = self.game.state.squads.get(carrier)
                    arrival = number if (data["to"] == guard.node and mover and mover.faction == guard.faction
                                         and mover.kind in {"worker", "wagon"}) else 0
                    delivered = False
                elif arrival and data.get("node") == guard.node and data.get("unit") == carrier:
                    if event.kind in {"cargo.transfer", "cargo.unload"}:
                        recipient = data.get("recipient")
                        if source == "cargo" and recipient == guard.id:
                            delivered = True
                        if source == "outpost" and event.kind == "cargo.unload" and recipient in {"", guard.node, None}:
                            delivered = True
            if not delivered:
                return []
            result.append(arrival)
        return sorted(set(result))

    def terminal(self, kind: str, key: str, beneficiary: str, pieces: list[MaterialLot],
                 receipt: int, *, exclude: str = "") -> None:
        """Count a terminal once, only if every consumed share supports the same entrance."""
        if not self.config or not beneficiary or not pieces:
            return
        tasks = self.state["tasks"]
        key = f"{kind}:{key}"
        if key in tasks:
            return
        events = [self._last_entrance(piece) for piece in pieces]
        if any(event is None for event in events):
            return
        entries = [event.data.get("facility_entry", {}) for event in events]
        edge = entries[0].get("edge")
        if not edge or edge == exclude or any(entry.get("edge") != edge for entry in entries):
            return
        facts = {"edge": edge, "beneficiary": beneficiary, "kind": kind, "terminal": receipt,
                 "shares": [{"lot": piece.number, "amount": piece.amount, "passage": event.id}
                            for piece, event in zip(pieces, events)], "credit": 0}
        tasks[key] = facts
        steward = entries[0]["steward"]
        version = entries[0]["version"]
        if steward and steward != beneficiary and all(entry["version"] == version
                and entry["steward"] == steward and entry["season"] == self.game.state.season for entry in entries):
            facts.update(steward=steward, version=version)
            facts["credit"] = self.game.emit("works.benefit", {
                "season": self.game.state.season, "edge": edge, "steward": steward,
                "beneficiary": beneficiary, "category": kind,
            })

            if self.game.compacts.records:
                self.game.compacts.credit(facts)

    def _counts(self) -> tuple[dict, dict]:
        usage: dict = {}
        benefits: dict = {}
        for task in self.state["tasks"].values():
            faction = task["beneficiary"]
            counts = usage.setdefault(task["edge"], {})
            counts[faction] = counts.get(faction, 0) + 1
            if task["credit"]:
                key = (task["edge"], task["version"], task["steward"])
                counts = benefits.setdefault(key, {})
                counts[faction] = min(self.config.use_cap, counts.get(faction, 0) + 1)
        return usage, benefits

    def settle_season(self, book: dict) -> str:
        usage, benefits = self._counts()
        scores = {f: 0 for f in self.game.scenario.factions}
        for (_, _, owner), counts in benefits.items():
            if len(counts) == len(scores) - 1:
                scores[owner] = max(scores[owner], sum(counts.values()))
        winners = [f for f, score in scores.items() if score and score == max(scores.values())]
        eligible = [edge for edge in self.config.gate_order if self.game.navigation.physical(edge)
                    and not self.state["facilities"][edge]["worn"] and len(usage.get(edge, {})) >= 2
                    and sum(usage[edge].values()) >= self.config.wear_uses]
        next_wear = max(eligible, key=lambda edge: sum(usage[edge].values()), default="")
        self.state["next_wear"] = next_wear
        book["works_result"] = {"scores": scores, "usage": usage, "next_wear": next_wear,
                                "receipts": [t["credit"] for t in self.state["tasks"].values() if t["credit"]],
                                "versions": [{"edge": e, "version": v, "steward": f, "beneficiaries": counts}
                                             for (e, v, f), counts in benefits.items()]}
        return winners[0] if len(winners) == 1 else ""

    def next_season(self) -> None:
        edge = self.state["next_wear"]
        if edge:
            self.state["facilities"][edge]["worn"] = True
            self.game.emit("works.worn", {"edge": edge, "delay": self.config.wear_delay})
        for task in self.state["tasks"].values():
            if task["credit"]:
                self.state.setdefault("archive", {})[str(task["credit"])] = task
        self.state.update(next_wear="", tasks={})
        for unit in self.game.state.squads.values():
            job = unit.job
            if job and job.kind == "inspect" and job.finish is not None:
                # The on-site team is already present at the opening of the new season.
                job.finish = self.game.state.second + self.config.inspection_seconds
                job.details["last_work"] = self.game.state.second

    def _crew(self, edge: str, kind: str = "maintain") -> Squad | None:
        return next((u for u in self.game.state.squads.values() if u.job and u.job.kind == kind
                     and u.job.details["edge"] == edge and u.job.finish is not None), None)

    def repair_eta(self, facility: dict, visible_units: set[str] | None = None) -> int | None:
        crew = self._crew(facility["edge"])
        if crew and (visible_units is None or crew.id in visible_units):
            return None if self.game.state.sites[facility["site"]].contested else crew.job.finish
        return None

    def delay(self, edge: str, at: int | None, visible_units: set[str] | None = None) -> int:
        facility = self.state["facilities"].get(edge)
        if not facility or not facility["worn"]:
            return 0
        eta = self.repair_eta(facility, visible_units) if at is not None else None
        return self.config.wear_delay if eta is None or at < eta else 0

    def _target(self, unit: Squad, kind: str, edge: str) -> dict:
        facility = self.state["facilities"].get(edge)
        require(unit.kind == "worker", "requires_worker")
        require(facility and self.game.navigation.physical(edge), "facility_unavailable")
        if kind == "inspect":
            require(facility["steward"] == unit.faction, "requires_facility_steward")
            require(facility["enabled"] != self.game.state.season, "already_inspected")
        else:
            require(facility["worn"], "maintenance_unnecessary")
            widen = self.game.scenario.edges[edge].widen
            require(not widen or self.game.state.projects[widen].state != "building", "worksite_occupied")
            require(self._crew(edge) in (None, unit), "worksite_occupied")
        return facility

    def order(self, unit: Squad, kind: str, edge: str, command: str) -> None:
        facility = self._target(unit, kind, edge)
        site = facility["site"]
        require(self.game.navigation.route(unit, site, strict=False) is not None, "no_route")
        job = self.game.economy.install(unit, kind, command, target=site, edge=edge, version=facility["version"])
        if unit.node == site:
            self.start(unit, job)

    def start(self, unit: Squad, job: Job) -> None:
        game = self.game
        facility = self._target(unit, job.kind, job.details["edge"])
        require(facility["version"] == job.details["version"], "facility_version_changed")
        require(not game.state.sites[unit.node].contested, "site_contested")
        if job.kind == "inspect":
            remaining = self.config.inspection_seconds
        else:
            work = facility["repair"]
            if not work:
                cost = self.config.repair_wood
                require(game.economy.can_stock(unit.faction, unit.node)
                        and game.economy.stock(unit.faction, unit.node, "wood") >= cost, "insufficient_site_wood")
                pieces = game.economy.adjust(unit.faction, unit.node, "wood", -cost)
                game.materials.add(("maintenance", facility["edge"]), "wood", cost, pieces=pieces)
                work.update(progress=0, labor={}, wood={unit.faction: cost})
            remaining = self.config.repair_seconds - work["progress"]
        job.finish = game.state.second + remaining
        job.details["last_work"] = game.state.second
        game.emit("works.started", {"edge": facility["edge"], "site": unit.node,
                                    "kind": job.kind, "finish": job.finish}, unit.faction)

    def advance(self, unit: Squad, job: Job) -> None:
        game = self.game
        facility = self.state["facilities"][job.details["edge"]]
        if job.details["version"] != facility["version"]:
            game.economy.fail(unit, "facility_version_changed")
            return
        if game.state.sites[unit.node].contested:
            if job.kind == "inspect":
                job.finish = None
            elif job.finish is not None:
                job.finish += 1
            game.navigation._wait(unit, "", "site_contested")
            return
        if job.finish is None:
            try:
                self.start(unit, job)
            except RuleError as error:
                game.economy.fail(unit, str(error))
            return
        now = game.state.second
        if now <= job.details["last_work"]:
            return
        job.details["last_work"] = now
        if job.kind == "maintain":
            work = facility["repair"]
            work["progress"] += 1
            counts = work["labor"]
            counts[unit.faction] = counts.get(unit.faction, 0) + 1
        if now < job.finish:
            return
        if job.kind == "maintain":
            cause = game.emit("works.repaired", {"edge": facility["edge"], "site": facility["site"]})
            owner = self._sign(facility, work["labor"], work["wood"], cause)
            pieces = game.materials.take(("maintenance", facility["edge"]), "wood", sum(work["wood"].values()))
            self.terminal("project", str(cause), owner, pieces, cause, exclude=facility["edge"])
            facility.update(worn=False, repair={})
        else:
            if facility["enabled"] != game.state.season:
                facility["enabled"] = game.state.season
                game.emit("works.inspected", {"edge": facility["edge"], "version": facility["version"],
                                              "site": unit.node, "steward": unit.faction})
        game.economy.finish(unit)

    def view(self, faction: str, observer: bool = False) -> dict:
        _, benefits = self._counts()
        facilities = []
        for edge, facility in self.state["facilities"].items():
            owner, version = facility["steward"], facility["version"]
            crew = self._crew(edge)
            visible = observer or faction and facility["site"] in self.game.visible_nodes(faction)
            record = {key: facility[key] for key in ("edge", "site", "project", "version", "steward", "worn")}
            signature = facility["signatures"][-1] if facility["signatures"] else {}
            record.update(joint=list(signature.get("joint", [])), labor=dict(signature.get("labor", {})),
                          wood=dict(signature.get("wood", {})), signature_receipt=signature.get("receipt", 0))
            record.update(open=self.game.navigation.physical(edge), eligible=facility["enabled"] == self.game.state.season,
                          delay=self.delay(edge, None), inspection_seconds=self.config.inspection_seconds,
                          repair_seconds=self.config.repair_seconds, repair_wood=self.config.repair_wood,
                          remaining_wood=0 if visible and facility["repair"] else self.config.repair_wood,
                          progress=facility["repair"].get("progress", 0) if visible else 0, crew=crew.id if crew and visible else "",
                          repair_eta=self.repair_eta(facility) if visible else None, beneficiaries=benefits.get((edge, version, owner), {}))
            facilities.append(record)
        proofs = []
        for task in self.state["tasks"].values():
            if task["credit"] and (observer or task["beneficiary"] == faction):
                proofs.append(self._proof(task, faction, observer))
        return {"facilities": facilities, "proofs": proofs}

    def _proof(self, task: dict, faction: str, observer: bool) -> dict:
        passages = sorted({s["passage"] for s in task["shares"] if observer
                           or faction in self.game.event(s["passage"]).audience})
        return {"public": task["credit"], "terminal": task["terminal"], "passages": passages}

    def _benefit_task(self, receipt: int) -> dict | None:
        task = self.state.get("archive", {}).get(str(receipt))
        if task is None:
            task = next((t for t in self.state["tasks"].values() if t["credit"] == receipt), None)
        return task

    def benefit_detail(self, receipt: int, faction: str, observer: bool) -> dict:
        task = self._benefit_task(receipt)
        return self._proof(task, faction, observer) if task and (observer or task["beneficiary"] == faction) else {}

    def honor_sources(self, book: dict) -> list[int]:
        result = book["works_result"]
        winner = book["honors"]["works"]
        if not winner:
            return result["receipts"]
        score = result["scores"][winner]
        versions = {(row["edge"], row["version"]) for row in result["versions"] if row["steward"] == winner
                    and len(row["beneficiaries"]) == len(self.game.scenario.factions) - 1
                    and sum(row["beneficiaries"].values()) == score}
        sources = []
        for receipt in result["receipts"]:
            task = self._benefit_task(receipt)
            if task and task["steward"] == winner and (task["edge"], task["version"]) in versions:
                sources.append(receipt)
        return sources
