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

    def observe_expiration(self, unit: Squad, order: Order, receipt: int) -> None:
        if unit.leg or not unit.blocked_edge or unit.cargo.get("grain", 0) < order.food:
            return
        for key in self.game.state.projects:
            spec = self.game.scenario.projects[key]
            if (self.accepting_pressure(key) and spec.trigger == "blocked_shipments"
                    and self._blocked(key, unit)):
                self._remember_pressure(key, unit, order, expired_receipt=receipt)

    def observe(self) -> None:
        game = self.game
        for key in game.state.projects:
            if not self.accepting_pressure(key):
                continue
            spec = game.scenario.projects[key]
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
            if game.state.growth_mode == "rules" and (evidence := self.candidates(key)):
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

    def open_issue(self, key: str, evidence: list[int]) -> int:
        game = self.game
        project = game.state.projects.get(key)
        require(project and project.state == "candidate", "unknown_or_open_issue")
        spec = game.scenario.projects[key]
        require(spec.trigger and len(set(evidence)) == spec.required_evidence, "invalid_issue_evidence")
        sources = set(game.state.growth_samples.get(key, ()))
        require(set(evidence) <= sources, "unknown_issue_evidence")
        events = [game.event(receipt) for receipt in evidence]
        require(len({event.data["order"] for event in events}) == spec.required_evidence
                and len({(event.data["edge"], bool(event.data.get("expired_receipt"))) for event in events}) == 1
                and all(game.state.second - event.second <= spec.evidence_window for event in events),
                "no_shared_pressure")
        project.state, project.evidence = "issue", sorted(evidence)
        project.issue_receipt = game.emit("project.issue", {
            "project": key, "node": spec.site, "edge": events[0].data["edge"],
            "order_count": spec.required_evidence, "evidence": project.evidence,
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

    def start(self, unit: Squad, job: Job) -> None:
        game = self.game
        key = job.details["project"]
        spec = game.scenario.projects[key]
        project = game.state.projects[key]
        require(project.state in {"approved", "building"}, "project_unavailable")
        require(project.surveyed or not spec.survey_node, "survey_required")
        require(not game.state.sites[unit.node].contested, "site_contested")
        require(not any(other is not unit and other.job and other.job.kind == "build"
                        and other.job.details["project"] == key and other.job.finish is not None
                        for other in game.state.squads.values()), "another_crew_building")
        deficit = self.wood_needed(key)
        if deficit:
            require(not job.details.get("funded_only"), "awaiting_project_wood")
            self.invest(unit.faction, key, deficit)
        project.state = "building"
        job.finish = game.state.second + spec.work_seconds - project.progress
        game.emit("project.started", {
            "project": key, "unit": unit.id, "node": unit.node,
            "finish": job.finish, "investors": dict(project.investment),
        })

    def progress(self, unit: Squad, job: Job) -> None:
        project = self.game.state.projects[job.details["project"]]
        project.progress += 1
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
        for investor, wood in project.investment.items():
            game.materials.take(("project", key, investor), "wood", wood)
        project.state = "open"
        project.built_at = game.state.second
        project.built_receipt = game.emit("project.opened", {
            "project": key, "node": unit.node, "unit": unit.id, "work": project.progress,
            "investors": dict(project.investment), "edges": list(spec.adoption_edges),
        })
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
