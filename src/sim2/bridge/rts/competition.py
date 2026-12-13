"""Realtime and accelerated coordination of strategy-world controllers."""

from __future__ import annotations

import logging
from threading import Event
from time import monotonic

from ...platform.rts.service import Session
from ...platform.rts.state import Command, RuleError
from .rules import RulesCommander
from .engineering import joint_options
from .valley import valley_goal
from .industry import investment, propose_charter


LOG = logging.getLogger(__name__)


class Competition:
    rules_interval = 12

    def __init__(self, session: Session, *, rules_enabled: bool = True, local_innovation: bool = False):
        self.session = session
        self.rules_enabled = rules_enabled
        self.local_innovation = local_innovation
        self.rules = RulesCommander()
        self.last_rules = -1
        self.models = None
        self.intermission_at: float | None = None

    def _run_rules(self, second: int) -> None:
        if self.last_rules == second or not self.rules_enabled:
            return
        self.last_rules = second
        if self.local_innovation and second % self.session.scenario.replanning_seconds == 0:
            work = self.session.role_work("inventor")
            if work and (proposal := propose_charter(work)):
                try:
                    self.session.local_invention(work, proposal)
                except RuleError as error:
                    if str(error) not in {"duplicate_charter", "stale_invention_evidence", "role_no_longer_enabled"}:
                        raise
        for faction in self.session.scenario.factions:
            view = self.session.view(faction)
            if self.models and view["control"][faction]["kind"] == "agent":
                self.models.continue_plan(view)
            if view["control"][faction]["kind"] != "rules":
                continue
            self.use_rules(faction, view)

    def use_rules(self, faction: str, view: dict, *, idle_only: bool = False) -> None:
        authority = view["control"][faction]
        proposals = self.rules.propose(view, lambda unit, target, delivery, entrance, return_exit: self.session.forecast(
            faction, unit, target, delivery=delivery, entrance=entrance, return_exit=return_exit,
        ))
        if self.local_innovation and not idle_only:
            if view.get("valley") and valley_goal(view) != "defense":
                proposals = self._join_works(view, proposals)
            compacts = view.get("valley", {}).get("compacts", {})
            choices = compacts.get("options", {})
            invited = {r["guest"] for r in compacts.get("records", {}).values()
                       if r["sponsor"] == faction and r["state"] in {"offered", "signed"}}
            for key, offer in choices.items():
                if key.startswith("invite:") and offer["parameters"]["guest"] in invited:
                    continue
                if key.startswith(("invite:", "sign:")):
                    proposals.append(offer)
                    break
        if self.local_innovation and not idle_only and (option := investment(view)):
            proposals.append(option)
        if idle_only:
            idle = {unit["id"] for unit in view["units"].values()
                    if unit["faction"] == faction and unit["stance"] == "idle"
                    and not (unit["job"] or unit["leg"] or unit["replacement"] or unit["dispatch"] or unit["escort"])}
            proposals = [proposal for proposal in proposals if proposal["object_id"] in idle]
        if not proposals:
            return
        commands = [Command(command_id=f"rules:{authority['epoch']}:{view['world_second']}:{index}",
                            controller_epoch=authority["epoch"], **proposal)
                    for index, proposal in enumerate(proposals)]
        try:
            source = "rules_fallback" if authority["kind"] == "agent" else "rules"
            self.session.submit_many(faction, source, commands)
        except RuleError as error:
            LOG.info("Commander %s no longer has its planning turn (%s)", faction, error)

    @staticmethod
    def _join_works(view: dict, proposals: list[dict]) -> list[dict]:
        home = view["factions"][view["faction"]]["home"]
        if view["stocks"][home].get("grain", 0) < 4:
            return proposals
        for key, offers in joint_options(view, proposals).items():
            project = view["projects"][key]
            if not project["funding"]["wood_needed"] or project["joint"]["pledged"] or any(
                    d["action"] == "haul" and d["parameters"].get("project") == key for d in proposals
            ) or project["funding"]["available_local_wood"] or view["world_second"] == view["season_began"]:
                crew = offers[0]
                worker = view["units"][crew["object_id"]]
                crew.update(if_version=worker["version"], replaces=(worker["job"] or {}).get("command_id", ""))
                selected = {d["object_id"] for d in offers}
                return offers + [d for d in proposals if d["object_id"] not in selected and not (
                    crew["action"] == "haul" and d["action"] == "haul" and d["parameters"].get("project") == key)]
        return proposals

    def advance(self, seconds: int) -> int:
        status = self.session.clock()
        while seconds > 0 and not status["paused"]:
            second = status["world_second"]
            if second % self.rules_interval == 0:
                self._run_rules(second)
            step = min(seconds, self.rules_interval - second % self.rules_interval)
            at = self.session.advance(step)
            seconds -= at - second
            status = self.session.clock()
            if at == second:
                break
        return status["world_second"]

    def realtime(self, stop: Event) -> None:
        wall = monotonic()
        residual = 0.0
        while not stop.wait(0.05):
            now = monotonic()
            clock = self.session.clock()
            try:
                if clock["paused"]:
                    residual = 0.0
                    self.continue_unattended(clock, now)
                else:
                    residual += (now - wall) * self.session.scenario.seconds_per_wall_second
                    whole = int(residual)
                    if whole:
                        self.advance(min(5, whole))
                        residual -= whole
                if self.models is not None:
                    self.models.poll()
            except RuleError as error:
                LOG.warning("Simulation step halted (%s)", error)
                stop.set()
            wall = now

    def continue_unattended(self, clock: dict, now: float) -> None:
        if not self.rules_enabled or not clock["intermission"] or clock["player_controlled"]:
            self.intermission_at = None
        elif self.intermission_at is None:
            self.intermission_at = now
        elif now - self.intermission_at >= 4.0:
            self.session.continue_unattended()
            self.intermission_at = None

    def complete_season(self) -> dict:
        if self.session.clock()["intermission"]:
            self.session.next_season()
        self.session.set_clock(False)
        self.advance(self.session.scenario.season_seconds)
        return self.session.view(observer=True)["books"][-1]
