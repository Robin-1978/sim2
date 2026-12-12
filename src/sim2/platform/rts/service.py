"""Single-writer strategy session and durability over the Platform WorldStore."""

from __future__ import annotations

from pathlib import Path
from threading import RLock
from typing import Any, Callable, TypeVar

from ...infra.storage.store import WorldStore
from ...world.rts.scenario import Scenario
from .engine import CommandSource, ControllerKind, Game, TickObserver
from .reports import related_facts
from .inputs import TimelineInput, apply_input
from .persistence import commit, open_live, save_new_copy
from .rights import permit_detail
from .state import Command, Receipt, require
from .timing import desktop_timing
from .views import event_view, preview, snapshot

T = TypeVar("T")
STORY_MILESTONES = {"project.issue", "project.opened", "project.adopted", "season.closed", "campaign.completed"}
VALLEY_MILESTONES = {"defense.qualified", "works.benefit", "works.signed", "works.worn", "works.repaired", "valley.honor"}


class Session:
    def __init__(self, scenario: Scenario, path: Path | None, *, use_saved_scenario: bool = False,
                 after_tick: TickObserver | None = None):
        self.lock = RLock()
        self.store = WorldStore(path) if path is not None else None
        self.scenario = scenario
        self._after_tick = after_tick
        self.last_saved = -1
        self.input_cursor = 0
        self.instance_id = ""
        self.world_epoch = ""
        self.game: Game
        if self.store is None:
            self.game = Game(scenario)
            self.instance_id = "rts-simulation"
            self.world_epoch = scenario.fingerprint
            return
        try:
            with self.store.transaction():
                self.game, identity, self.input_cursor = open_live(
                    self.store, scenario, use_saved_scenario=use_saved_scenario,
                )
                self.scenario = self.game.scenario
                self.instance_id, self.world_epoch = identity["instance"], identity["epoch"]
                self.last_saved = self.game.state.revision
        except BaseException:
            self.store.close()
            raise

    def _transact(self, change: Callable[[Game], T], *, entry: TimelineInput | None = None) -> T:
        with self.lock:
            saved = self.game.checkpoint()
            cursor = self.input_cursor
            try:
                if self.store is None:
                    return change(self.game)
                with self.store.transaction():
                    head = self.store.repositories.metadata.get("rts.head")
                    require(head["revision"] == self.last_saved and head["inputs"] == cursor,
                            "save_open_in_another_process")
                    value = change(self.game)
                    now = self.game.state
                    if now.revision != self.last_saved or len(now.events) != saved[2]:
                        cursor = commit(self.store, now, old_cursor=saved[2], input_cursor=cursor, entry=entry)
            except BaseException:
                self.game.restore(saved)
                raise
            self.last_saved = self.game.state.revision
            self.input_cursor = cursor
            return value

    def _apply(self, action: str, **arguments: Any) -> Any:
        with self.lock:
            entry = TimelineInput(sequence=self.input_cursor + 1, second=self.game.state.second,
                                  action=action, arguments=arguments)
            return self._transact(lambda game: apply_input(game, entry), entry=entry)

    def view(self, faction: str = "", *, observer: bool = False, timing: bool = False) -> dict:
        with self.lock:
            view = snapshot(self.game, faction, observer=observer)
            if timing:
                view["timing"] = desktop_timing(self.game, faction, set(view["units"]))
            if view["handoff"] and self.store is not None:
                view["handoff"]["saved_second"] = self.game.state.second
            return {**view,
                    "instance_id": self.instance_id, "world_epoch": self.world_epoch}

    def evidence(self, faction: str, receipt: int, *, observer: bool = False) -> dict:
        with self.lock:
            event = self.game.event(receipt)
            require(observer or not event.audience or faction in event.audience, "unknown_receipt")
            view = event_view(self.game, event, faction, observer=observer)
            if event.kind == "works.benefit":
                proof = self.game.works.benefit_detail(receipt, faction, observer)
                if proof:
                    view["data"]["evidence"] = [proof["terminal"], *proof["passages"]]
            return view

    def history(self, faction: str, *, season: int = 0, node: str = "", object_id: str = "",
                before: int = 0, observer: bool = False) -> dict:
        with self.lock:
            require(0 <= season <= self.game.state.season, "unknown_season")
            require(not node or node in self.scenario.nodes, "unknown_node")
            require(len(object_id) <= 128 and before >= 0, "invalid_history_filter")
            rows = []
            for event in reversed(self.game.state.events):
                if ((before and event.id >= before) or (season and event.season != season)
                        or (event.audience and faction not in event.audience and not observer)):
                    continue
                data = event.data
                if node and node not in (data.get("node"), data.get("from"), data.get("to")):
                    continue
                if object_id and not any(data.get(key) == object_id for key in (
                        "object", "unit", "order", "project", "permit", "assurance", "exchange", "edge", "command")):
                    continue
                if event.kind in self.game.reportable_kinds() or node or object_id:
                    rows.append(event_view(self.game, event, faction, observer=observer))
                if len(rows) == 20:
                    break
            return {"events": rows, "before": rows[-1]["id"] if len(rows) == 20 else 0}

    def road_right(self, faction: str, permit: str, unit: str = "", *, observer: bool = False) -> dict:
        with self.lock:
            return permit_detail(self.game, faction, permit, unit, observer=observer)

    def forecast(self, faction: str, unit: str, target: str, *, route: list[str] | None = None,
                 delivery: bool = False, entrance: str = "", return_node: str | None = None,
                 return_exit: str = "", dispatch: bool = False, min_grain: int = 2, max_fee: int = 1,
                 order_id: str = "", after_repair: str = "") -> dict:
        with self.lock:
            return preview(self.game, faction, unit, target, route=route, delivery=delivery, entrance=entrance,
                           return_node=return_node, return_exit=return_exit, dispatch=dispatch,
                           min_grain=min_grain, max_fee=max_fee, order_id=order_id, after_repair=after_repair)

    def submit(self, faction: str, source: CommandSource, command: Command) -> Receipt:
        return self.submit_many(faction, source, [command])[0]

    def submit_many(self, faction: str, source: CommandSource, commands: list[Command]) -> list[Receipt]:
        return self._apply("commands", faction=faction, source=source,
                           commands=[command.model_dump(mode="json") for command in commands])

    def advance(self, seconds: int) -> int:
        return self._transact(lambda game: game.advance(seconds, after_tick=self._after_tick))

    def set_clock(self, paused: bool) -> None:
        self._apply("clock", paused=paused)

    def open_fair(self, faction: str, calendar: dict) -> None:
        self._apply("open_fair", faction=faction, calendar=calendar)

    def set_road_obstruction(self, edge: str, blocked: bool) -> int:
        """Commit a structural condition from a trusted world input."""
        return self._apply("road_condition", edge=edge, blocked=blocked)

    def next_season(self) -> None:
        self._apply("next_season")

    def continue_unattended(self) -> None:
        self._apply("continue_unattended")

    def set_controller(self, faction: str, kind: ControllerKind) -> int:
        return self._apply("control", faction=faction, kind=kind)

    def take_control(self, faction: str, opponent: ControllerKind) -> None:
        self._apply("take_control", faction=faction, opponent=opponent)

    def configure_opponents(self, kind: ControllerKind, *, preserve_player: bool = False) -> None:
        options = {"preserve_player": True} if preserve_player else {}
        self._apply("opponents", kind=kind, **options)

    def player_faction(self) -> str:
        with self.lock:
            return next((faction for faction, control in self.game.state.control.items() if control.kind == "player"), "")

    def submit_plan(self, faction: str, began: int, epoch: int, summary: dict, commands: list[Command]) -> int:
        with self.lock:
            require(began >= self.game.state.began, "stale_season")
            return self._apply("plan", faction=faction, began=began, epoch=epoch, summary=summary,
                               commands=[command.model_dump(mode="json") for command in commands])

    def local_invention(self, work: dict, proposal: dict) -> None:
        self._apply("local_invention", work=work, proposal=proposal)

    def role_work(self, role: str) -> dict:
        with self.lock:
            game = self.game
            if role == "inventor":
                return game.industry.opportunity()
            if role in {"director", "god"}:
                work = game.projects.review_work(role)
                if work and self.scenario.valley:
                    facilities = game.works.view("", False)["facilities"]
                    work["valley"] = {"main_post": game.state.valley["main_post"],
                                     "worn_entrances": [{"edge": f["edge"], "extra_seconds": f["delay"]}
                                                        for f in facilities if f["worn"]]}
                return work
            elif role == "story":
                used = {note["sources"][-1] for note in game.state.notes.values()}
                recent = None
                for offset, event in enumerate(reversed(game.state.events)):
                    if event.season < game.state.season - 1:
                        break
                    if event.audience or event.kind not in game.reportable_kinds() or event.id in used:
                        continue
                    valley_milestone = self.scenario.valley and event.kind in VALLEY_MILESTONES and (
                        event.kind != "valley.honor" or bool(event.data["faction"]))
                    if event.kind in STORY_MILESTONES or valley_milestone:
                        recent = event
                        break
                    if offset < 50 and recent is None:
                        recent = event
                if recent is not None:
                    return {"fact": event_view(game, recent, "", observer=False),
                            "related": [event_view(game, fact, "", observer=False) for fact in related_facts(game, recent)],
                            "places": {key: value.name for key, value in self.scenario.nodes.items()},
                            "factions": {key: value.name for key, value in self.scenario.factions.items()},
                            **({"valley": True} if self.scenario.valley else {})}
            return {}

    def submit_role(self, role: str, began: int, work: dict, result: dict) -> int:
        with self.lock:
            require(role == "story" or began >= self.game.state.began, "stale_season")
            return self._apply("role", role=role, began=began, work=work, result=result)

    def record_model_call(self, faction: str, role: str, iteration: int, context: str, usage: dict, metrics: dict) -> None:
        from ..model_audit import ModelAuditService

        with self.lock:
            if self.store is not None:
                ModelAuditService(self.store).record_model_call(faction or role, role, "rts." + role, iteration,
                    context, {"received": True}, "received", usage, metrics)

    def audit_plan(self, role: str, began: int, result: str, *, faction: str = "", iterations: int = 0,
                   project: str = "") -> None:
        options = {"project": project} if project else {}
        self._apply("audit", role=role, began=began, result=result, faction=faction, iterations=iterations, **options)

    def clock(self) -> dict:
        with self.lock:
            state = self.game.state
            return {"world_second": state.second, "paused": state.paused, "intermission": state.intermission,
                    "season": state.season, "season_end": self.game.season_end, "revision": state.revision,
                    "player_controlled": any(control.kind == "player" for control in state.control.values())}

    def save_copy(self, destination: Path) -> Path:
        with self.lock:
            require(self.store is not None, "requires_saved_game")
            return save_new_copy(self.store, destination)

    def close(self) -> None:
        if self.store is not None:
            self.store.close()
