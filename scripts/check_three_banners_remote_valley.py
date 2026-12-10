"""Replay a complete valley season containing genuinely remote commander decisions."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from concurrent.futures import wait
from contextlib import closing
from functools import partial
from pathlib import Path

from sim2.bridge.rts.balance import trial_scenario
from sim2.bridge.rts.competition import Competition
from sim2.bridge.rts.models import ModelCommanders
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command
from sim2.world.rts.scenario import Scenario
from worlds import world_path


def play(args) -> dict:
    if args.db.exists():
        raise FileExistsError(args.db)
    args.db.parent.mkdir(parents=True, exist_ok=True)
    scenario = Scenario.from_package(world_path(args.world), scoring="valley")
    if args.index is not None:
        scenario = trial_scenario(scenario, args.index, "base")
    faction = next(f for f, spec in scenario.factions.items()
                   if spec.policy == {"defense": "cooperation", "works": "engineering"}[args.route])
    with closing(Session(scenario, args.db)) as session:
        runner = Competition(session)
        with closing(ModelCommanders(session, partial(runner.use_rules, idle_only=True), "remote")) as models:
            for _ in range(1, args.season):
                runner.complete_season()
            if session.clock()["intermission"]:
                session.next_season()
            session.set_clock(False)
            began = session.clock()["world_second"]
            # Start from an explicit competing commitment, so a genuine model replacement is distinguishable.
            if args.season == 1:
                control = session.view(faction)["control"][faction]
                worker = next(u for u in session.view(faction)["units"].values()
                              if u["faction"] == faction and u["kind"] == "worker")
                order = Command(command_id="probe:opening-production", controller_epoch=control["epoch"],
                                object_id=worker["id"], action="collect", if_version=worker["version"],
                                parameters={"target": scenario.factions[faction].home, "resource": "grain",
                                            "repeat": True, "until_stock": 16})
                session.submit(faction, "rules", order)
                session.advance(1)
            # World time stays fixed while the provider is answering. Between the indicated turns normal
            # rules control advances every participant through production, travel and settlement.
            for offset in sorted(set(args.at or [1, 181, 481])):
                now = session.clock()["world_second"]
                runner.advance(max(0, began + offset - now))
                session.set_controller(faction, "agent")
                models.poll()
                pending = models.tasks.get(faction)
                if pending:
                    wait([pending.future], timeout=scenario.model_timeout + 1)
                models.poll()
                session.advance(1)
                session.set_controller(faction, "rules")
            runner.advance(began + scenario.season_seconds - session.clock()["world_second"])
            book = session.view(observer=True)["books"][-1]
            events = session.game.state.events
            plans = [e for e in events if e.season == args.season and e.kind == "model.plan" and e.data["faction"] == faction]
            commands = {e.data["command"]: e for e in events if e.kind == "command.accepted" and
                        e.season == args.season and e.data["source"] == "agent" and e.data["faction"] == faction}
            linked = [{"plan": p.id, "began": p.data["began"], "orders": [
                {"receipt": commands[k].id, "action": commands[k].data["action"],
                 "object": commands[k].data["object"], "replaces": commands[k].data["replaces"],
                 "parameters": commands[k].data["parameters"]} for k in p.data["commands"] if k in commands
            ]} for p in plans]
            tally = Counter(e.data["source"] for e in events if e.season == args.season and e.kind == "command.accepted")
            audits = Counter(e.data["result"] for e in events if e.season == args.season and e.kind == "model.audit")
            evidence = [dict(id=e.id, kind=e.kind, second=e.second, data=e.data) for e in events
                        if e.season == args.season and e.kind in {"works.signed", "works.benefit", "works.inspected",
                        "defense.qualified", "defense.supply_proven", "unit.trained", "valley.honor"}]
    return {"world": args.world, "seed": scenario.seed, "index": args.index, "route": args.route,
            "season": args.season, "faction": faction, "remote_turns": linked, "model_audit": dict(audits),
            "commands_by_source": dict(tally), "rules_control_between_remote_turns": True,
            "honors": book["honors"], "evidence": evidence, "replay": Replay.read(args.db).verify()}


def command_chains(report: dict, events) -> list[dict]:
    """Match a model order to the carrier or builder actually credited by settlement."""
    index = {event.id: event for event in events}
    side, route = report["faction"], report["route"]
    season = [e for e in events if e.season == report["season"]]
    honor = next((e for e in season if e.kind == "valley.honor"
                  and e.data["track"] == route and e.data["faction"] == side), None)
    chains = []
    if not honor:
        return chains
    for turn in report["remote_turns"]:
        for order in turn["orders"]:
            receipt = order["receipt"]
            for event in season:
                link = None
                if route == "defense" and event.kind == "defense.supply_proven" and order["action"] == "haul":
                    meal = index[event.data["meal"]]
                    arrivals = [index[r] for r in event.data["arrivals"]]
                    supplied = next((a for a in arrivals if a.data.get("unit") == order["object"]), None)
                    if (supplied and event.data["faction"] == side and
                            meal.data["unit"] == order["parameters"].get("recipient")):
                        link = [supplied.id, meal.id, event.id]
                elif route == "works" and event.kind == "works.signed" and event.data["steward"] == side:
                    built = index[event.data["cause"]]
                    if (built.data.get("unit") == order["object"] and
                            event.data["project"] == order["parameters"].get("project") and
                            order["action"] in {"build", "haul"}):
                        link = [built.id, event.id, *honor.data["sources"]]
                if not link or link[0] <= receipt:
                    continue
                intervening = any(receipt < other.id < link[0] and other.kind == "command.accepted"
                                  and other.data["faction"] == side and other.data["object"] == order["object"]
                                  for other in season)
                if not intervening:
                    chains.append({"plan": turn["plan"], "accepted": receipt, "world_facts": link, "honor": honor.id})
    return chains


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--world", default="three_banners")
    parser.add_argument("--route", choices=["defense", "works"], required=True)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--season", default=1, type=int)
    parser.add_argument("--index", type=int)
    parser.add_argument("--at", action="append", type=int, help="model decision offset within chosen season")
    parser.add_argument("--audit-existing", action="store_true", help="verify provenance in the saved report and replay")
    args = parser.parse_args()
    evidence = json.loads(args.output.read_text()) if args.audit_existing else play(args)
    replay = Replay.read(args.db)
    evidence["replay"] = replay.verify()
    evidence["command_chains"] = command_chains(evidence, replay.saved.events)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: evidence[k] for k in ("world", "route", "faction", "honors", "model_audit",
                                                "commands_by_source", "replay")}, ensure_ascii=False))
    if evidence["honors"][args.route] != evidence["faction"] or not evidence["command_chains"]:
        raise SystemExit("Requested honor or accepted remote command missing; report preserved.")


if __name__ == "__main__":
    main()
