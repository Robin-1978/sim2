"""Run the obstruction fixture into a two-season campaign with three remote commanders."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from contextlib import closing
from functools import partial
from pathlib import Path
from threading import Event, Thread
from time import monotonic

from sim2.agents.engine import AgentEngine, AgentTask
from sim2.agents.session import AgentTurn
from sim2.bridge.rts.models import ModelCommanders
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.world.rts.scenario import Scenario
from three_banners_obstruction import CLOSE, DETOUR, DETOUR_WAGON, EDGE, REOPEN, ObstructionRun, stage_obstruction
from worlds import world_path


DELAYED_FACTION = "stone"
SPEED = 12.0


class CampaignCommanders(ModelCommanders):
    """Hold one genuine response at the transport boundary until another turn has started."""

    def __init__(self, runner: ObstructionRun):
        super().__init__(runner.session, partial(runner.use_rules, idle_only=True), "remote")
        self.release = Event()
        self.delayed_result = ""
        self.delayed_turn = None
        self.overlapping_request = None
        self.opening_quote = {}
        self.delay_engine = False

    def _engine(self, role: str) -> AgentEngine:
        engine = super()._engine(role)
        if role != "commander" or not self.delay_engine:
            return engine
        run = engine.run

        def delayed(task: AgentTask) -> AgentTurn:
            try:
                turn = run(task)
                self.delayed_result = turn.result["status"]
                return turn
            finally:
                self.release.wait(45.0)

        engine.run = delayed
        return engine

    def _request(self, key: str, role: str, second: int, context: dict, *, faction: str = "", epoch: int = 0,
                 cursor: int = 0) -> None:
        # _request creates a dedicated engine synchronously. Select it from
        # the request metadata before dispatch, independent of prompt format.
        self.delay_engine = (faction, second) == (DELAYED_FACTION, CLOSE)
        try:
            super()._request(key, role, second, context, faction=faction, epoch=epoch, cursor=cursor)
        finally:
            self.delay_engine = False
        if faction == "lantern" and second == CLOSE:
            self.opening_quote = context["freight_choices"][DETOUR_WAGON]["reroute"]
        if faction != DELAYED_FACTION:
            return
        if second == CLOSE:
            self.delayed_turn = self.tasks[key].future
        elif self.delayed_turn and self.delayed_turn.running() and not self.release.is_set():
            self.overlapping_request = second
            self.release.set()


def watch(runner: ObstructionRun, commanders: CampaignCommanders) -> None:
    stop = Event()
    worker = Thread(target=runner.realtime, args=(stop,), daemon=True)
    worker.start()
    began, next_log = monotonic(), CLOSE + 480
    try:
        while not stop.wait(0.12):
            clock = runner.session.clock()
            if clock["world_second"] >= next_log:
                print(json.dumps({"world_second": clock["world_second"], "season": clock["season"]}), flush=True)
                next_log += 480
            if clock["intermission"] and clock["season"] == 2:
                return
            if not worker.is_alive() or monotonic() - began > 400.0:
                break
        raise RuntimeError("Autonomous clock did not reach the end of season two")
    finally:
        stop.set()
        commanders.release.set()
        worker.join()


def evidence(session: Session, model: CampaignCommanders) -> dict:
    events = session.game.state.events
    plans = [e for e in events if e.kind == "model.plan"]
    command_ids = {(e.data["faction"], command): e.id for e in plans for command in e.data["commands"]}
    commands = [e for e in events if e.kind == "command.accepted"
                and (e.data["faction"], e.data["command"]) in command_ids]
    activity = {str(season): {faction: dict(Counter(e.data["action"] for e in commands
                                                   if e.season == season and e.data["faction"] == faction))
                              for faction in session.scenario.factions}
                for season in (1, 2)}
    old_timeout = [e.id for e in events if e.kind == "model.audit" and e.data["began"] == CLOSE
                   and DELAYED_FACTION in e.audience and e.data["result"] == "wall_timeout"]
    late_plan = [e.id for e in plans if e.data["began"] == CLOSE and e.data["faction"] == DELAYED_FACTION]
    reroute = next((e for e in commands if e.data["action"] == "reroute" and e.data["object"] == DETOUR_WAGON
                    and CLOSE <= e.second < REOPEN and e.data["parameters"]["route"] == DETOUR), None)
    order = session.view("lantern")["orders"].get("order:2", {})
    manifest = session.evidence("lantern", order["manifest"]) if order.get("manifest") else {}
    road_receipts = {receipt for batch in manifest.get("data", {}).get("batches", []) for receipt in batch["receipts"]}
    actual_roads = [e.data["edge"] for e in events if e.id in road_receipts and e.kind == "road.passed"]
    deliveries = [{"receipt": e.id, "second": e.second, "season": e.season, **e.data}
                  for e in events if e.kind == "order.delivered"]
    books = session.view(observer=True)["books"]
    return {
        "speed": SPEED,
        "obstruction": {"edge": EDGE, "closes": CLOSE, "opens": REOPEN},
        "delayed_response": {"faction": DELAYED_FACTION, "first_second": CLOSE, "result": model.delayed_result,
                             "timeout_receipts": old_timeout, "later_request_started": model.overlapping_request,
                             "late_plan_receipts": late_plan},
        "reroute": {"quote_at_closure": model.opening_quote, "command_receipt": reroute.id if reroute else None,
                    "plan_receipt": command_ids[("lantern", reroute.data["command"])] if reroute else None,
                    "manifest": manifest.get("id"), "roads": actual_roads, "delivered": order.get("delivered")},
        "from_actual_model_plans": activity,
        "deliveries": deliveries,
        "season_books": books,
        "model_audit_results": dict(Counter(e.data["result"] for e in events if e.kind == "model.audit")),
        "world_roles_completed": dict(Counter(e.data["role"] for e in events if e.kind == "model.role_settled")),
        "negotiations": [{"receipt": e.id, "kind": e.kind, "season": e.season, "second": e.second, **e.data}
                         for e in events if e.kind in {"agreement.offered", "agreement.signed", "agreement.paid",
                                                     "exchange.offered", "exchange.completed"}],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True, help="new campaign save, alongside a JSON evidence file")
    args = parser.parse_args()
    if args.db.exists():
        parser.error("--db must name a new save")
    args.db.parent.mkdir(parents=True, exist_ok=True)
    scenario = Scenario.from_package(world_path("three_banners")).model_copy(update={"seconds_per_wall_second": SPEED})
    with closing(Session(scenario, args.db)) as session:
        stage_obstruction(session)
        session.configure_opponents("agent")
        session.set_clock(False)
        runner = ObstructionRun(session)
        runner.rules_enabled = True
        assert runner.advance(CLOSE - session.clock()["world_second"]) == CLOSE
        with closing(CampaignCommanders(runner)) as commanders:
            runner.models = commanders
            commanders.poll()
            watch(runner, commanders)
            report = evidence(session, commanders)
    report["replay"] = Replay.read(args.db).verify()
    destination = args.db.with_suffix(".json")
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"evidence": str(destination), "replay": report["replay"]}, ensure_ascii=False))
    late, detour = report["delayed_response"], report["reroute"]
    assert late["result"] == "accepted" and len(late["timeout_receipts"]) == 1 and not late["late_plan_receipts"]
    assert late["later_request_started"], "The next request did not overlap the expired transport"
    assert detour["quote_at_closure"]["route"] == DETOUR and detour["command_receipt"]
    assert detour["roads"][-3:] == DETOUR and detour["delivered"] <= detour["quote_at_closure"]["deadline"]
    assert all(all(factions.values()) for factions in report["from_actual_model_plans"].values())
    assert any(order["season"] == 2 for order in report["deliveries"]) and len(report["season_books"]) == 2


if __name__ == "__main__":
    main()
