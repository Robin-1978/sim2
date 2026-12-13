"""Run unprompted multi-season decisions. No injected orders or forced inventions."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import wait
from contextlib import closing
from functools import partial
import json
from pathlib import Path

from sim2.bridge.rts.competition import Competition
from sim2.bridge.rts.models import ModelCommanders
from sim2.bridge.rts.strategy import recheck
from sim2.platform.rts.engine import Game
from sim2.platform.rts.inputs import apply_input
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.state import Command
from sim2.platform.rts.service import Session
from sim2.world.rts.scenario import Scenario
from worlds import world_path


def execution_report(events) -> dict:
    """Count confirmed commands separately from autonomous follow-through and timeouts."""
    plans = {}
    orders = Counter()
    links = []
    for event in events:
        data = event.data
        if event.kind == "model.plan":
            plans[event.id] = event
        elif event.kind in {"command.accepted", "command.rejected"}:
            origin = data["source"]
            if origin == "agent" and data["command"].startswith("mandate:"):
                _, receipt, second, _ = data["command"].split(":")
                source = plans[int(receipt)]
                mandate = source.data["mandate"]
                assert source.season == event.season and source.data["faction"] == data["faction"]
                assert source.data["epoch"] == data["epoch"]
                assert mandate["issued"] < int(second) < mandate["until"]
                origin = "mandate"
                links.append({"receipt": event.id, "plan": source.id, "path": mandate["path"]})
            orders[origin + "." + event.kind.split(".")[1]] += 1
    return {"counts": orders, "delegated": links}


def audit_screening(db: Path) -> dict:
    """Inspect the original orders at their submission times without altering the replay."""
    replay = Replay.read(db)
    counts = Counter()
    reasons = Counter()
    with closing(Session(replay.scenario, None)) as session:
        session.game = game = Game(replay.scenario, replay.base.model_copy(deep=True))
        for entry in replay.inputs:
            game.advance(entry.second - game.state.second)
            if entry.action == "plan":
                side = entry.arguments["faction"]
                commands = [Command.model_validate(item) for item in entry.arguments["commands"]]
                screened = []
                kept = recheck(commands, session.view(side), screened, session)
                reasons.update(row["reason"] for row in screened)
                for c in commands:
                    receipt = replay.saved.receipts[game.key(side, c.command_id)]
                    counts[receipt.status + ("_kept" if c in kept else "_screened")] += 1
            apply_input(game, entry)
        game.advance(replay.saved.second - game.state.second)
        assert game.state.events == replay.saved.events
    return {"original_outcomes": counts, "reasons": reasons}


def compare_trip(db: Path, receipt: int) -> dict:
    """Freeze subsequent decisions and remove one limited dispatch from its batch."""
    replay = Replay.read(db)
    event = next((e for e in replay.saved.events if e.id == receipt and e.kind == "command.accepted"
                  and e.data["action"] == "dispatch"), None)
    if not event:
        raise ValueError("Expected an accepted dispatch receipt")
    for index, entry in enumerate(replay.inputs):
        if entry.action not in {"commands", "plan"} or entry.arguments["faction"] != event.data["faction"]:
            continue
        commands = entry.arguments["commands"]
        if any(c["command_id"] == event.data["command"] and
               (c["parameters"].get("compact") or "wait_until" in c["parameters"]) for c in commands):
            break
    else:
        raise ValueError("No matching single-trip input")
    before = replay.reconstruct(entry.second, after_input=index)
    result = {"receipt": receipt, "second": entry.second, "faction": event.data["faction"]}
    for branch in ("with_trip", "without_trip"):
        game = Game(replay.scenario, before.model_copy(deep=True))
        kept = [c for c in commands if branch == "with_trip" or c["command_id"] != event.data["command"]]
        if kept or entry.action == "plan":
            trial = entry.model_copy(update={"arguments": {**entry.arguments, "commands": kept}})
            apply_input(game, trial)
        game.advance(game.season_end - game.state.second)
        game.materials.validate()
        book = game.state.books[-1]
        result[branch] = {"honors": book["honors"], "versions": book["works_result"]["versions"],
                          "delivered": {side: row["delivered"] for side, row in book["standings"].items()},
                          "winners": book["campaign"]}
    return result


def compare_batch(db: Path, started: int) -> dict:
    """Fork two seconds before a recorded batch. Freeze new decisions on both sides."""
    replay = Replay.read(db)
    batches = [e for e in replay.saved.events if e.kind == "industry.started" and e.second == started]
    if len(batches) != 1:
        raise ValueError("Supply the start second of one unambiguous batch")
    batch = batches[0]
    owner, node = batch.data["faction"], batch.data["node"]
    before = replay.reconstruct(started - 2)
    control = before.control[owner]
    result = {"owner": owner, "from": before.second, "through": batch.data["finish"]}
    for label in ("enabled", "stopped"):
        game = Game(replay.scenario, before.model_copy(deep=True))
        branch = game.state.workshops[owner]
        ticket = "compare-stop-" + str(batch.id)
        if label == "stopped":
            game.enqueue(owner, control.kind, Command(
                command_id=ticket, action="regulate", object_id=node, controller_epoch=control.epoch,
                parameters={"version": branch.version, "enabled": False, "charter": branch.charter}))
        game.advance(result["through"] - before.second)
        if game.state.second != result["through"]:
            raise ValueError("Select a batch within one season")
        if label == "stopped" and game.state.receipts[game.key(owner, ticket)].status != "accepted":
            raise ValueError("Unable to pause this branch")
        game.materials.validate()
        result[label] = {"stock": {key: game.economy.stock(owner, node, key) for key in ("wood", "grain")},
                         "uses": branch.uses - before.workshops[owner].uses, "next_finish": branch.finish}
    return result


def run(db: Path, world: str, seasons: int, interval: int) -> dict:
    if db.exists() or seasons < 1 or interval < 1:
        raise ValueError("Supply a new database, positive season count and interval")
    scenario = Scenario.from_package(world_path(world), scoring="valley")
    reviews = []
    with closing(Session(scenario, db)) as session:
        runner = Competition(session)
        fallback = partial(runner.use_rules, idle_only=True)
        with closing(ModelCommanders(session, fallback, "remote")) as models:
            session.configure_opponents("agent")
            for season in range(1, seasons + 1):
                if season > 1:
                    session.next_season()
                session.set_clock(False)
                while not session.clock()["intermission"]:
                    models.poll()
                    for task in models.tasks.values():
                        if task.faction:
                            review = task.context["strategic_review"]
                            reviews.append({"began": task.second, "side": task.faction,
                                            "path": review["active"], "alerts": review["alerts"],
                                            "previous": review["previous"].get("path"),
                                            "book_count": len(review["books"])})
                    wait([t.future for t in models.tasks.values()], timeout=scenario.model_timeout + 1)
                    models.poll()
                    end = session.clock()["world_second"] + interval
                    while not session.clock()["intermission"] and session.clock()["world_second"] < end:
                        now = session.clock()["world_second"]
                        if now % runner.rules_interval == 0:
                            for side in scenario.factions:
                                models.continue_plan(session.view(side))
                        session.advance(min(end - now, runner.rules_interval - now % runner.rules_interval))
                    print("tick", session.clock()["world_second"], flush=True)
        events = session.game.state.events
        plans = [dict(second=e.second, mandate=e.data.get("mandate"), compact=e.data.get("compact_choice"),
                      joint=e.data.get("joint_project"), side=e.data["faction"], strategy=e.data.get("strategy"),
                      screened=[a["reason"] for a in e.data["screened"]], commands=e.data["commands"])
                 for e in events if e.kind == "model.plan"]
        orders = [dict(id=e.id, second=e.second, kind=e.kind, **{k: e.data[k] for k in
                  ("source", "action", "command", "reason", "object")}) for e in events
                  if e.kind in {"command.accepted", "command.rejected"}]
        milestones = [e.model_dump() for e in events if e.kind.startswith(("industry.", "compact.", "works.", "defense."))
                      or e.kind in {"order.delivered", "guard.hungry", "valley.honor", "project.adopted"}]
        audits = Counter(e.data["result"] for e in events if e.kind == "model.audit")
        books = [b["honors"] for b in session.game.state.books]
        champions = [b["campaign"] for b in session.game.state.books if b["season"] % scenario.campaign_seasons == 0]
        proof = [b["works_result"]["versions"] for b in session.game.state.books]
    return {"execution": execution_report(events), "interval": interval, "world_paused_during_inference": True, "reviews": reviews,
            "plans": plans, "orders": orders, "milestones": milestones, "audit": audits,
            "world": world, "champions": champions, "works_versions": proof,
            "honors": books, "replay": Replay.read(db).verify()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--world", default="three_banners")
    parser.add_argument("--seasons", type=int, default=2)
    parser.add_argument("--interval", type=int, default=180)
    parser.add_argument("--compare-trip", type=int, help="branch on an accepted single-trip command receipt")
    parser.add_argument("--compare-batch", type=int, help="compare one recorded batch with production stopped")
    parser.add_argument("--audit-screening", action="store_true", help="check existing plans against the new filters")
    parser.add_argument("--execution", action="store_true", help="verify saved mandate sources and show counts")
    args = parser.parse_args()
    if args.execution:
        replay = Replay.read(args.db)
        print(json.dumps({**execution_report(replay.saved.events), "replay": replay.verify()}))
        raise SystemExit
    if args.audit_screening:
        print(json.dumps(audit_screening(args.db), ensure_ascii=False))
        raise SystemExit
    if args.compare_trip is not None:
        print(json.dumps(compare_trip(args.db, args.compare_trip), ensure_ascii=False))
        raise SystemExit
    if args.compare_batch is not None:
        print(json.dumps(compare_batch(args.db, args.compare_batch), ensure_ascii=False))
        raise SystemExit
    report = run(args.db, args.world, args.seasons, args.interval)
    args.db.with_suffix(".json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(report["replay"], report["audit"], report["honors"])
