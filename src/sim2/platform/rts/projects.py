"""Evidence-backed regional issues, surveyed works and route adoption."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .state import Event, Job, MaterialLot, Order, Squad, require

if TYPE_CHECKING:
    from .engine import Game


class Projects:
    def __init__(self, game: Game):
        self.game = game

    def _blocked(self, key: str, unit: Squad) -> bool:
        spec = self.game.scenario.projects[key]
        if spec.trigger == "blocked_shipments":
            return unit.blocked_reason in {"permit_required", "gate_contested"}
        return unit.blocked_edge == spec.trigger_edge and unit.blocked_reason == "busy"

    def accepting_pressure(self, key: str) -> bool:
        game = self.game
        spec = game.scenario.projects[key]
        return (game.state.projects[key].state == "candidate" and bool(spec.trigger)
                and (not spec.requires_adoption or game.state.projects[spec.requires_adoption].state == "adopted"))

    def _remember_pressure(self, key: str, unit: Squad, order: Order, *, expired_receipt: int = 0) -> None:
        game = self.game
        receipt = game.emit("world.transport_pressure", {
            "project": key, "edge": unit.blocked_edge, "node": unit.node, "unit": unit.id,
            "faction": unit.faction, "order": order.id, "wait": game.state.second - unit.blocked_since,
            "reason": unit.blocked_reason, **({"expired_receipt": expired_receipt} if expired_receipt else {}),
        }, *game.observers_at(unit.node, unit.faction))
        game.state.growth_samples.setdefault(key, []).append(receipt)
        self.retain_candidate(key)

    def observe_expiration(self, unit: Squad, order: Order, receipt: int) -> None:
        if unit.leg or not unit.blocked_edge or unit.cargo.get("grain", 0) < order.food:
            return
        for key in self.game.state.projects:
            spec = self.game.scenario.projects[key]
            if (self.accepting_pressure(key) and spec.trigger == "blocked_shipments"
                    and self._blocked(key, unit)):
                self._remember_pressure(key, unit, order, expired_receipt=receipt)

    def observe_civic_pressure(self, key: str) -> None:
        """Two genuinely loaded teams held at the same contested gate can petition for a bypass."""
        game = self.game
        spec = game.scenario.projects[key]
        if spec.trigger != "blocked_shipments" or key in game.state.review_evidence:
            return
        by_edge: dict[str, list[Squad]] = {}
        for unit in game.state.squads.values():
            edge = unit.blocked_edge
            if (unit.kind == "guard" or unit.leg or not unit.job or unit.blocked_reason != "gate_contested"
                    or edge not in game.scenario.valley.gate_order or not unit.cargo
                    or game.state.second - unit.blocked_since < spec.wait_seconds):
                continue
            road = game.scenario.edges[edge]
            if road.project == key or not road.gate or not game.state.sites[road.gate].contested:
                continue
            by_edge.setdefault(edge, []).append(unit)
        for edge, units in sorted(by_edge.items()):
            # Splitting one material lot between several carriers cannot create a second load.
            used, sources = set(), []
            for unit in sorted(units, key=lambda u: u.id):
                lots = {lot.number for resource in unit.cargo
                        for lot in game.materials.lots(("cargo", unit.id), resource)}
                if lots and lots.isdisjoint(used):
                    used.update(lots)
                else:
                    continue
                sources.append(unit)
            if len(sources) < spec.required_evidence:
                continue
            for unit in sources:
                game.emit("world.cargo_delayed", {"project": key, "edge": edge, "unit": unit.id,
                          "wait": game.state.second - unit.blocked_since, "cargo": dict(unit.cargo)}, unit.faction)
            evidence = game.emit("world.contested_freight", {"project": key, "edge": edge,
                                 "loads": len(sources), "wait": spec.wait_seconds})
            game.state.review_evidence[key] = [evidence]
            break

    def observe(self) -> None:
        game = self.game
        for key in game.state.projects:
            if not self.accepting_pressure(key):
                continue
            spec = game.scenario.projects[key]
            if game.scenario.valley:
                self.observe_civic_pressure(key)
            sources = game.state.growth_samples.setdefault(key, [])
            known = {(event.data["order"], event.data["edge"]) for event in (game.event(id_) for id_ in sources)
                     if not event.data.get("expired_receipt")}
            for unit in sorted(game.state.squads.values(), key=lambda squad: squad.id):
                order = game.state.orders.get(unit.order_id)
                if (not order or unit.leg or not unit.blocked_edge or not self._blocked(key, unit)
                        or unit.cargo.get("grain", 0) < order.food
                        or game.state.second - unit.blocked_since < spec.wait_seconds):
                    continue
                sample = order.id, unit.blocked_edge
                if sample in known:
                    continue
                self._remember_pressure(key, unit, order)
                known.add(sample)
            if game.state.growth_mode == "rules" and (evidence := game.state.review_evidence.get(key) or self.candidates(key)):
                self.open_issue(key, evidence)

    def pressure_groups(self, key: str, viewer: str | None = None) -> list[list[Event]]:
        game = self.game
        spec = game.scenario.projects[key]
        by_cause: dict[tuple[str, bool], dict[str, Event]] = {}
        for receipt in game.state.growth_samples.get(key, ()):
            event = game.event(receipt)
            if (game.state.second - event.second > spec.evidence_window
                    or viewer is not None and event.audience and viewer not in event.audience):
                continue
            cause = (event.data["edge"], bool(event.data.get("expired_receipt")))
            by_cause.setdefault(cause, {}).setdefault(event.data["order"], event)
        return [list(events.values()) for _, events in sorted(by_cause.items())]

    def candidates(self, key: str) -> list[int]:
        required = self.game.scenario.projects[key].required_evidence
        for group in self.pressure_groups(key):
            if len(group) >= required:
                return sorted(event.id for event in group)[:required]
        return []

    def retain_candidate(self, key: str) -> None:
        state = self.game.state
        if state.rules_protocol >= 2 and state.growth_mode == "agent" and key not in state.review_evidence:
            if facts := self.candidates(key):
                state.review_evidence[key] = facts

    def concentrated_freight(self, book: Event) -> dict:
        """An alternate trade road is worth debating when several suppliers depend on one entrance."""
        if book.kind != "season.closed":
            return {}
        entrances: dict[str, list[str]] = {}
        total = 0
        for faction, row in book.data["standings"].items():
            for order_id in row["orders"]:
                order = self.game.state.orders[order_id]
                delivery = self.game.event(order.receipt)
                total += 1
                # One relayed order may arrive through several gates. It cannot
                # establish dependence on a single gate.
                used = delivery.data.get("entrances", [delivery.data["entrance"]])
                if len(used) == 1 and used[0]:
                    entrances.setdefault(used[0], []).append(faction)
        for edge, trips in entrances.items():
            suppliers = sorted(set(trips))
            if len(trips) >= 4 and len(trips) * 4 >= 3 * total and len(suppliers) >= 2:
                return {"edge": edge, "orders": len(trips), "total": total, "suppliers": suppliers,
                        "season": book.season, "book": book.id}
        return {}

    def worn_entrance(self, book: Event) -> dict:
        if not self.game.scenario.valley or book.kind != "season.closed":
            return {}
        report = book.data.get("works_result", {})
        edge = report.get("next_wear", "")
        uses = report.get("usage", {}).get(edge, {})
        if not edge or len(uses) < 2 or sum(uses.values()) < self.game.scenario.valley.wear_uses:
            return {}
        return {"edge": edge, "uses": sum(uses.values()), "beneficiaries": sorted(uses),
                "season": book.season, "book": book.id}

    def review_season(self, book: Event) -> None:
        game = self.game
        if game.state.rules_protocol < 2:
            return
        wear = self.worn_entrance(book)
        freight = self.concentrated_freight(book)
        if not (wear or freight):
            return
        for key, spec in game.scenario.projects.items():
            if (spec.trigger == "blocked_shipments" and self.accepting_pressure(key)
                    and (freight or game.scenario.edges[wear["edge"]].project != key)):
                # A prior petition keeps its place even if a later book uses a different entrance.
                game.state.review_evidence.setdefault(key, self.candidates(key) or [book.id])

    def review_fact(self, receipt: int) -> dict:
        event = self.game.event(receipt)
        fact = event.model_dump(exclude={"audience"})
        if event.kind == "season.closed":
            fact["data"] = self.concentrated_freight(event) or self.worn_entrance(event)
        return fact

    def review_work(self, role: str) -> dict:
        game = self.game
        state = game.state
        for key in sorted(state.projects, key=lambda project: (state.review_attempts.get(f"{role}:{project}", -1), project)):
            token = f"{role}:{key}"
            if state.review_deferred.get(token, 0) > state.second:
                continue
            project = state.projects[key]
            if role == "director" and project.state == "candidate":
                ids = state.review_evidence.get(key) or self.candidates(key)
            elif role == "god" and project.state == "issue":
                ids = project.evidence
            else:
                continue
            if not ids:
                continue
            spec = game.scenario.projects[key]
            site_wood = sum(stock.get("wood", 0) for stock in state.stocks[spec.site].values())
            crew_on_site = any(unit.kind == "worker" and unit.node == spec.site and not unit.leg
                               for unit in state.squads.values())
            reasons = []
            if token not in state.review_deferred:
                if site_wood < self.wood_needed(key):
                    reasons.append("await_site_wood")
                if not crew_on_site:
                    reasons.append("await_site_crew")
                if game.scenario.valley:
                    if state.sites[spec.site].contested:
                        reasons.append("site_contested")
                    facility = game.works.facility_for(key)
                    if facility and facility["repair"] and game.scenario.edges[facility["edge"]].widen == key:
                        reasons.append("worksite_occupied")
            return {"project": key, "name": spec.name, "site": spec.site, "issue": project.issue_receipt,
                    "facts": [self.review_fact(id_) for id_ in ids],
                    "wood": spec.wood, "site_wood": site_wood, "crew_on_site": crew_on_site,
                    "work_seconds": spec.work_seconds, "survey": spec.survey_node,
                    "opens": [edge for edge, road in game.scenario.edges.items() if road.project == key],
                    "widens": [edge for edge, road in game.scenario.edges.items() if road.widen == key],
                    "edges": list(spec.adoption_edges), "requires_opposing_meeting": spec.trigger == "lane_queue",
                    "defer_reasons": reasons, "review_seconds": game.scenario.replanning_seconds}
        return {}

    def defer_review(self, role: str, work: dict, reason: str) -> int:
        game = self.game
        key = work["project"]
        current = self.review_work(role)
        require(current.get("project") == key and reason in current["defer_reasons"], "review_condition_changed")
        if role == "director":
            require({fact["id"] for fact in work["facts"]} == {fact["id"] for fact in current["facts"]},
                    "director_evidence_outside_work_item")
        else:
            require(work["issue"] == current["issue"], "god_proposal_outside_work_item")
        token = f"{role}:{key}"
        revisit = game.state.second + game.scenario.replanning_seconds
        game.state.review_deferred[token] = revisit
        game.state.review_attempts[token] = game.state.second
        return game.emit("project.review_deferred", {"role": role, "project": key, "node": current["site"],
                         "reason": reason, "revisit": revisit, "issue": current["issue"]})

    def open_issue(self, key: str, evidence: list[int]) -> int:
        game = self.game
        project = game.state.projects.get(key)
        require(project and project.state == "candidate", "unknown_or_open_issue")
        spec = game.scenario.projects[key]
        retained = game.state.review_evidence.get(key)
        concentration, wear, contest = {}, {}, {}
        if spec.trigger == "blocked_shipments" and len(evidence) == 1 and retained == evidence:
            fact = game.event(evidence[0])
            concentration = self.concentrated_freight(fact)
            wear = self.worn_entrance(fact)
            if fact.kind == "world.contested_freight" and game.scenario.valley and fact.data["project"] == key:
                contest = fact.data
        if concentration:
            basis = {"edge": concentration["edge"], "order_count": concentration["orders"],
                     "concentration": concentration}
        elif wear and game.scenario.edges[wear["edge"]].project != key:
            basis = {"edge": wear["edge"], "wear": wear}
        elif contest:
            basis = {"edge": contest["edge"], "contested_loads": contest["loads"]}
        else:
            require(spec.trigger and len(evidence) == len(set(evidence)) == spec.required_evidence,
                    "invalid_issue_evidence")
            require(set(evidence) <= set(game.state.growth_samples.get(key, ())), "unknown_issue_evidence")
            events = [game.event(receipt) for receipt in evidence]
            require(len({event.data["order"] for event in events}) == spec.required_evidence
                    and len({(event.data["edge"], bool(event.data.get("expired_receipt"))) for event in events}) == 1
                    and (all(game.state.second - event.second <= spec.evidence_window for event in events)
                         or retained == sorted(evidence)), "no_shared_pressure")
            basis = {"edge": events[0].data["edge"], "order_count": spec.required_evidence}
        game.state.review_evidence.pop(key, None)
        project.state, project.evidence = "issue", sorted(evidence)
        project.issue_receipt = game.emit("project.issue", {
            "project": key, "node": spec.site, **basis, "evidence": project.evidence,
        })
        return project.issue_receipt

    def approve(self, key: str, issue: int) -> int:
        game = self.game
        project = game.state.projects.get(key)
        require(project and project.state == "issue" and project.issue_receipt == issue, "invalid_project_issue")
        spec = game.scenario.projects[key]
        project.state = "approved"
        return game.emit("project.approved", {
            "project": key, "node": spec.site, "survey": spec.survey_node,
            "wood": spec.wood, "work_seconds": spec.work_seconds, "issue": issue,
        })

    def approve_ready(self) -> None:
        game = self.game
        if game.state.growth_mode == "rules":
            for key, project in game.state.projects.items():
                if project.state == "issue" and game.event(project.issue_receipt).second < game.state.second:
                    self.approve(key, project.issue_receipt)

    def arrive_survey(self, unit: Squad, job: Job) -> None:
        game = self.game
        spec = game.scenario.projects[job.details["project"]]
        if job.details["returning"] and unit.node == spec.site:
            game.economy.finish(unit)
        elif unit.node == spec.survey_node:
            job.finish = game.state.second + spec.survey_seconds

    def wood_needed(self, key: str) -> int:
        return self.game.scenario.projects[key].wood - sum(self.game.state.projects[key].investment.values())

    def invest(self, faction: str, key: str, wood: int) -> int:
        game = self.game
        project = game.state.projects.get(key)
        require(project and project.state == "approved", "project_not_accepting_investment")
        spec = game.scenario.projects[key]
        require(game.economy.can_stock(faction, spec.site)
                and game.economy.stock(faction, spec.site, "wood") >= wood, "insufficient_site_wood")
        require(wood <= self.wood_needed(key), "project_already_funded")
        pieces = game.economy.adjust(faction, spec.site, "wood", -wood)
        return self.credit_investment(faction, key, wood, pieces)

    def credit_investment(self, faction: str, key: str, wood: int, pieces: list[MaterialLot]) -> int:
        game = self.game
        project, spec = game.state.projects[key], game.scenario.projects[key]
        project.investment[faction] = project.investment.get(faction, 0) + wood
        receipt = game.emit("project.invested", {"project": key, "faction": faction, "node": spec.site, "wood": wood})
        game.materials.add(("project", key, faction), "wood", wood, pieces=pieces, receipt=receipt)
        return receipt

    def crews(self, key: str) -> list[Squad]:
        return [u for u in self.game.state.squads.values() if u.job and u.job.kind == "build"
                and u.job.details["project"] == key and u.job.finish is not None]

    def active_crew(self, key: str) -> Squad | None:
        return next(iter(self.crews(key)), None)

    def joint_teams(self, key: str) -> list[Squad]:
        return [u for u in self.game.state.squads.values() if u.job and not u.replacement
                and u.job.details.get("joint") and u.job.details.get("project") == key]

    def _assemble(self, key: str) -> None:
        game = self.game
        teams = self.joint_teams(key)
        if len({u.faction for u in teams}) != len(game.scenario.factions):
            return
        ready = {u.faction for u in teams if u.job.kind == "build" and not u.leg and u.node == u.job.target}
        if len(ready) < len(game.scenario.factions):
            # A detour or a withdrawal must never give a partner an indefinite veto.
            cutoff = game.works.state.setdefault("assembly", {}).setdefault(key, game.state.second + 60)
            require(game.state.second >= cutoff, "assembling_crews")

    def start(self, unit: Squad, job: Job) -> None:
        game = self.game
        key = job.details["project"]
        spec = game.scenario.projects[key]
        project = game.state.projects[key]
        require(project.state in {"approved", "building"}, "project_unavailable")
        require(project.surveyed or not spec.survey_node, "survey_required")
        require(not game.state.sites[unit.node].contested, "site_contested")
        if game.scenario.valley:
            facility = game.works.facility_for(key)
            if facility and game.scenario.edges[facility["edge"]].widen == key:
                require(not facility["repair"], "worksite_occupied")
        for crew in self.crews(key):
            require(crew is unit or (job.details.get("joint") and crew.job.details.get("joint")
                    and crew.faction != unit.faction), "another_crew_building")
        deficit = self.wood_needed(key)
        if deficit:
            require(not job.details.get("funded_only"), "awaiting_project_wood")
            self.invest(unit.faction, key, deficit)
        if job.details.get("joint"):
            if project.state == "approved":
                self._assemble(key)
            game.navigation._clear_wait(unit)
            game.state.valley["works"].setdefault("joint_labor", {}).setdefault(key, {})
        project.state = "building"
        job.finish = game.state.second + spec.work_seconds - project.progress
        game.emit("project.started", {
            "project": key, "unit": unit.id, "node": unit.node,
            "finish": job.finish, "investors": dict(project.investment),
        })

    def progress(self, unit: Squad, job: Job) -> None:
        project = self.game.state.projects[job.details["project"]]
        project.progress += 1
        if self.game.scenario.valley:
            key = job.details["project"]
            self.game.works.labor(key, unit.faction)
            if job.details.get("joint"):
                labor = self.game.works.state["joint_labor"][key]
                labor[unit.faction] = labor.get(unit.faction, 0) + 1
                # Keep a conservative ETA if all other crews withdraw. The last
                # actual unit of work completes the project exactly once.
                left = self.game.scenario.projects[key].work_seconds - project.progress
                job.finish = self.game.state.second + left
        if self.game.scenario.assurance_enabled and unit.faction not in project.work_factions:
            project.work_factions.append(unit.faction)

    def stop(self, unit: Squad, job: Job) -> None:
        game = self.game
        project = game.state.projects[job.details["project"]]
        if project.state == "building" and job.finish is not None:
            game.emit("project.work_stopped", {
                "project": project.id, "unit": unit.id, "node": unit.node, "progress": project.progress,
            })

    def completed_work(self, unit: Squad, job: Job) -> None:
        game = self.game
        key = job.details["project"]
        project = game.state.projects[key]
        spec = game.scenario.projects[key]
        if job.kind == "survey":
            if not project.surveyed:
                project.surveyed = True
                game.emit("project.surveyed", {
                    "project": key, "unit": unit.id, "node": unit.node,
                    "passages": unit.trip_events[-1:],
                })
            job.target = spec.site
            job.details["returning"] = True
            job.finish = None
            job.route.clear()
            job.route_locked = False
            return
        pieces = []
        for investor, wood in project.investment.items():
            pieces.extend(game.materials.take(("project", key, investor), "wood", wood))
        project.state = "open"
        project.built_at = game.state.second
        project.built_receipt = game.emit("project.opened", {
            "project": key, "node": unit.node, "unit": unit.id, "work": project.progress,
            "investors": dict(project.investment), "edges": list(spec.adoption_edges),
        })
        if game.scenario.valley:
            game.works.completed_project(key, pieces, project.built_receipt)
            if job.details.get("joint"):
                for other in self.crews(key):
                    if other is not unit:
                        game.economy.finish(other)
        game.visibility_invalidate()
        game.economy.finish(unit)

    def record_adoption(self, unit: Squad, order: Order) -> None:
        game = self.game
        for key, project in game.state.projects.items():
            if project.state != "open" or project.built_at is None:
                continue
            spec = game.scenario.projects[key]
            trail = spec.adoption_edges
            if not trail:
                continue
            length = len(trail)
            for index in range(len(unit.trip) - length + 1):
                evidence = unit.trip_events[index:index + length]
                if tuple(unit.trip[index:index + length]) != trail:
                    continue
                passages = [game.event(receipt) for receipt in evidence]
                if spec.trigger == "lane_queue":
                    if not any(at >= project.built_at for event in passages
                               for at in event.data.get("crossing_from", {}).values()):
                        continue
                elif any(event.data["entered"] < project.built_at for event in passages):
                    continue
                if any(event.data["order"] != order.id for event in passages):
                    continue
                project.state = "adopted"
                project.adopted_receipt = game.emit("project.adopted", {
                    "project": key, "order": order.id, "node": game.scenario.market.node,
                    "faction": unit.faction, "delivery": order.receipt, "passages": evidence,
                })
                break
