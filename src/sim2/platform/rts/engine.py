"""Deterministic integer-second authority for a configured strategy world."""

from __future__ import annotations

import json
from copy import deepcopy
from hashlib import sha256
from typing import Callable, Literal

from ...world.rts.scenario import Scenario
from .assurance import Assurances
from .civic_works import CivicWorks
from .commands import Orders
from .compacts import Compacts
from .economy import Economy
from .industry import Industry
from .fair import Consignments
from .exchange import ExchangeLedger
from .market import Market
from .materials import MaterialLedger
from .navigation import Navigation
from .projects import Projects
from .reports import related_facts, report_text
from .state import Command, Event, Match, Pending, Receipt, RuleError, initial_match, require
from .territory import Territory
from .valley import ValleyCampaign

ControllerKind = Literal["player", "rules", "agent"]
CommandSource = Literal["player", "rules", "agent", "rules_fallback"]
Checkpoint = tuple[Match, list[Event], int]
TickObserver = Callable[[Match], None]
REPORTABLE = {
    "order.delivered", "guard.retreated", "site.occupied", "project.issue", "project.opened",
    "project.adopted", "season.closed", "agreement.paid", "agreement.breached", "campaign.completed",
    "exchange.settled", "road.obstructed", "road.reopened",
}

CURRENT_REPORTABLE = REPORTABLE | {"project.approved", "project.review_deferred", "assurance.fulfilled",
                                  "assurance.breached", "exchange.completed", "market.diversion_offered",
                                  "market.diversion_paid", "market.diversion_expired"}


class Game:
    def __init__(self, scenario: Scenario, state: Match | None = None):
        self.scenario = scenario
        self.state = state if state is not None else initial_match(scenario)
        self.materials = MaterialLedger(self)
        self.fair = Consignments(self)
        self.economy = Economy(self)
        self.industry = Industry(self)
        self.navigation = Navigation(self)
        self.market = Market(self)
        self.assurances = Assurances(self)
        self.territory = Territory(self)
        self.exchanges = ExchangeLedger(self)
        self.projects = Projects(self)
        self.orders = Orders(self)
        self.compacts = Compacts(self)
        self.works = CivicWorks(self)
        self.valley = ValleyCampaign(self)
        self._visible_nodes: dict[str, set[str]] = {}
        if state is None:
            self.materials.seed()
            self.market.publish()

    @property
    def season_end(self) -> int:
        return self.state.began + self.scenario.season_seconds

    def event(self, receipt: int) -> Event:
        if receipt < 1 or receipt > len(self.state.events):
            raise RuleError("unknown_receipt")
        return self.state.events[receipt - 1]

    def emit(self, kind: str, data: dict, *audience: str) -> int:
        length = len(self.state.events) + 1
        self.state.events.append(Event(id=length, second=self.state.second, kind=kind,
                                       data=deepcopy(data), audience=tuple(sorted(set(audience))),
                                       season=self.state.season))
        return length

    def priority(self, faction: str) -> int:
        names = tuple(self.scenario.factions)
        return (names.index(faction) - self.state.season + 1 - self.scenario.priority_offset) % len(names)

    def visibility_invalidate(self) -> None:
        self._visible_nodes.clear()

    def visible_nodes(self, faction: str) -> set[str]:
        if faction not in self._visible_nodes:
            nodes = {unit.node for unit in self.state.squads.values() if unit.faction == faction}
            if self.state.rules_protocol < 2:
                nodes.update(unit.leg.destination for unit in self.state.squads.values()
                             if unit.faction == faction and unit.leg)
            visible = set(nodes)
            for node in nodes:
                visible.update(self.scenario.edges[edge].other(node) for edge in self.navigation.adjacent[node]
                               if self.navigation.physical(edge))
            self._visible_nodes[faction] = visible
        return self._visible_nodes[faction]

    def observers_at(self, node: str, subject: str) -> list[str]:
        return [faction for faction in self.scenario.factions
                if faction == subject or node in self.visible_nodes(faction)]

    def observe(self) -> None:
        from .views import public_unit

        for faction, sightings in self.state.sightings.items():
            visible = self.visible_nodes(faction)
            for unit in self.state.squads.values():
                if unit.faction != faction and unit.node in visible:
                    sightings[unit.id] = public_unit(unit, self.state.second)

    def upgrade_sightings(self) -> None:
        # Recheck the last sighting at its original second. A unit that has
        # since returned home should retain the memory of places it reached.
        remembered = sorted(((value["observed"], faction, unit, value["node"])
                             for faction, sightings in self.state.sightings.items()
                             for unit, value in sightings.items()), reverse=True)
        positions = {faction: {u.id: u.node for u in self.state.squads.values() if u.faction == faction}
                     for faction in self.scenario.factions}
        blocked = set(self.state.blocked_edges)
        cursor = len(self.state.events)
        for second, faction, unit, node in remembered:
            while cursor and self.state.events[cursor - 1].second > second:
                cursor -= 1
                event = self.state.events[cursor]
                data = event.data
                if event.kind == "road.passed":
                    positions[data["faction"]][data["unit"]] = data["from"]
                elif event.kind == "unit.trained":
                    squad = self.state.squads[data["unit"]]
                    positions[squad.faction].pop(squad.id, None)
                elif event.kind == "road.obstructed":
                    blocked.discard(data["edge"])
                elif event.kind == "road.reopened":
                    blocked.add(data["edge"])
            own = set(positions[faction].values())
            if node in own:
                continue
            for edge in self.navigation.adjacent[node]:
                road = self.scenario.edges[edge]
                project = self.state.projects.get(road.project)
                if (edge not in blocked and road.other(node) in own
                        and (project is None or project.built_at is not None and project.built_at <= second)):
                    break
            else:
                del self.state.sightings[faction][unit]
        self.visibility_invalidate()
        self.observe()

    def checkpoint(self) -> Checkpoint:
        events = self.state.events
        snapshot = self.state.model_copy(update={"events": []}).model_copy(deep=True)
        return snapshot, events, len(events)

    def restore(self, checkpoint: Checkpoint) -> None:
        snapshot, events, length = checkpoint
        del events[length:]
        snapshot.events = events
        self.state = snapshot
        self.visibility_invalidate()

    def set_clock(self, paused: bool) -> None:
        require(not self.state.intermission or paused, "season_finished")
        if self.state.paused == paused:
            return
        self.state.paused = paused
        self.state.revision += 1
        self.emit("clock.paused" if paused else "clock.started", {"second": self.state.second})

    def control(self, faction: str, kind: ControllerKind) -> int:
        control = self.state.control.get(faction)
        require(control is not None, "unknown_faction")
        if control.kind != kind:
            control.kind = kind
            control.epoch += 1
            self.state.revision += 1
            self.emit("faction.controller", {"faction": faction, "controller": kind, "epoch": control.epoch})
        return control.epoch

    @staticmethod
    def key(faction: str, command_id: str) -> str:
        return f"{faction}/{command_id}"

    def enqueue(self, faction: str, source: CommandSource, command: Command) -> Receipt:
        state = self.state
        control = state.control.get(faction)
        require(control is not None, "unknown_faction")
        authority = "agent" if source == "rules_fallback" else source
        require(control.kind == authority, "controller_not_authorized")
        key = self.key(faction, command.command_id)
        raw = json.dumps(command.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        digest = sha256(raw.encode("utf-8")).hexdigest()
        if key in state.requests:
            require(state.requests[key] == digest, "command_id_conflict")
            return state.receipts[key]
        require(not state.intermission, "season_finished")
        require(control.epoch == command.controller_epoch, "stale_controller_epoch")
        receipt = Receipt(command_id=command.command_id, status="queued", second=state.second,
                          object_id=command.object_id)
        state.requests[key] = digest
        state.receipts[key] = receipt
        state.pending.append(Pending(faction=faction, source=source, command=command))
        state.revision += 1
        return receipt

    def accept_pending(self) -> None:
        pending = self.state.pending
        self.state.pending = []
        for request in sorted(pending, key=lambda row: self.priority(row.faction)):
            faction, command = request.faction, request.command
            key = self.key(faction, command.command_id)
            saved = self.checkpoint()
            try:
                control = self.state.control[faction]
                authority = "agent" if request.source == "rules_fallback" else request.source
                require(control.kind == authority and control.epoch == command.controller_epoch,
                        "stale_controller_epoch")
                self.orders.issue(faction, command)
            except RuleError as error:
                self.restore(saved)
                self._resolve(key, request, "rejected", str(error))
            else:
                self._resolve(key, request, "accepted")

    def _resolve(
        self, key: str, request: Pending, status: Literal["accepted", "rejected"], reason: str = "",
    ) -> None:
        command = request.command
        receipt = self.emit("command." + status, {
            "command": command.command_id, "action": command.action, "faction": request.faction,
            "source": request.source, "object": command.object_id, "replaces": command.replaces,
            "reason": reason, "epoch": command.controller_epoch,
            "parameters": command.parameters, "if_version": command.if_version,
        }, request.faction)
        self.state.receipts[key] = Receipt(command_id=command.command_id, object_id=command.object_id,
                                           second=self.state.second, status=status, reason=reason, evidence=receipt)

    def advance(self, seconds: int = 1, *, after_tick: TickObserver | None = None) -> int:
        require(type(seconds) is int and seconds >= 0, "invalid_elapsed_seconds")
        for _ in range(seconds):
            if self.state.paused or self.state.intermission:
                break
            self._tick()
            if after_tick is not None:
                after_tick(self.state)
        return self.state.second

    def _tick(self) -> None:
        first_event = len(self.state.events)
        self.state.second += 1
        self.state.started = True
        self.state.revision += 1
        self.navigation.progress()
        self.orders.install_replacements()
        self.fair.settle()
        if self.state.workshops:
            self.industry.tick()
        self.economy.advance()
        self.exchanges.settle()
        self.economy.settle_rations()
        demand_boundary = (self.state.second - self.state.began) % self.scenario.market.demand_seconds == 0
        if demand_boundary:
            self.market.demand()
        self.market.produce_rewards()
        self.territory.advance()
        self.market.track_routes()
        self.projects.observe()
        self.projects.approve_ready()
        self.market.expire()
        self.territory.expire()
        self.exchanges.expire()
        if self.scenario.valley:
            self.valley.tick(first_event)
        if self.state.second == self.season_end:
            for request in self.state.pending:
                self._resolve(self.key(request.faction, request.command.command_id), request, "rejected", "season_finished")
            self.state.pending.clear()
            self.market.review_season()
        else:
            if demand_boundary:
                self.market.publish()
            self.accept_pending()
            self.market.continue_dispatches()
            self.navigation.launch()
        self.observe()
        if self.state.growth_mode == "rules":
            self._record_reports()
        elif self.state.rules_protocol >= 2 and self.state.intermission:
            self.record_settlement_reports()

    def reportable_kinds(self) -> set[str]:
        if self.state.charters:
            return self._base_reportable() | {"industry.chartered", "industry.opened", "industry.adopted"}
        return self._base_reportable()

    def _base_reportable(self) -> set[str]:
        if self.scenario.valley:
            return CURRENT_REPORTABLE | {"defense.qualified", "works.signed", "works.inspected",
                                        "works.benefit", "works.worn", "works.repaired", "valley.honor"}
        if self.state.rules_protocol < 2:
            return REPORTABLE
        return CURRENT_REPORTABLE

    def record_settlement_reports(self) -> None:
        if not self.state.intermission:
            return
        used = {note["sources"][-1] for note in self.state.notes.values()}
        settlement = [fact for fact in self.state.events if fact.season == self.state.season
                      and fact.kind in {"season.closed", "campaign.completed"} and fact.id not in used]
        for fact in settlement:
            self.record_report(fact.kind, "", [fact.id])

    def _record_reports(self) -> None:
        visible = [event for event in self.state.events[self.state.story_cursor:] if event.kind in self.reportable_kinds()]
        if visible:
            reported = {source for note in self.state.notes.values() for source in note["sources"]}
            for event in visible:
                if event.id not in reported:
                    related = related_facts(self, event) if self.state.rules_protocol >= 2 else []
                    self.record_report(event.kind, "", [*(e.id for e in related), event.id], event.audience)
        self.state.story_cursor = len(self.state.events)

    def record_report(self, headline: str, body: str, sources: list[int], audience: tuple[str, ...] = ()) -> int:
        require(len(sources) == len(set(sources)) and 1 <= len(sources) <= 6, "invalid_story_evidence")
        require(bool(headline) and len(headline) <= 100 and len(body) <= 600, "invalid_story_text")
        require(all(any(faction in event.audience for faction in audience)
                    and set(audience) <= set(event.audience) or not event.audience
                    for event in (self.event(receipt) for receipt in sources)), "private_story_evidence")
        key = ",".join(str(source) for source in sorted(sources))
        require(key not in self.state.notes, "story_already_recorded")
        latest = self.event(sources[-1])
        if self.state.rules_protocol >= 2:
            require(all(note["sources"][-1] != latest.id for note in self.state.notes.values()), "story_already_recorded")
            title, facts = report_text(self, latest.kind, latest.data)
            if title:
                headline, body = title, facts
        record = {"title": headline, "body": body, "sources": sources, "node": latest.data.get("node", ""),
                  "subject": latest.data, "event": latest.kind, "audience": list(audience),
                  "second": self.state.second}
        id_ = self.emit("story.recorded", record, *audience)
        self.state.notes[key] = {**record, "id": id_}
        return id_
