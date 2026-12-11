"""Compare the two playable tea-pass openings against keeping the same order."""

import argparse
import json
from contextlib import closing
from pathlib import Path

from sim2.bridge.rts.competition import Competition
from sim2.bridge.rts.openings import create_opening
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command
from sim2.world.rts.scenario import Scenario
from worlds import world_path


def compare_opening(directory: Path, opening: str, *, active_opponents: bool = False) -> dict:
    package = world_path("three_banners_tea_pass")
    scenario = Scenario.from_package(package, scoring="valley")
    initial = directory / "start.sqlite"
    directory.mkdir(parents=True, exist_ok=False)
    create_opening(package, opening, initial, scoring="valley")
    actions = ["wait", "guard"]
    if opening == "east_detour":
        actions.append("reroute")
    wagon = "mabang:wagon:1"
    with closing(Session(scenario, initial)) as session:
        initial_view = session.view("mabang")
        for action in actions:
            session.save_copy(directory / f"{action}.sqlite")
    started = initial_view["world_second"]
    branches = {}
    for action in actions:
        path = directory / f"{action}.sqlite"
        with closing(Session(scenario, path)) as session:
            view = session.view("mabang")
            quote = None
            if action != "wait":
                target = "mabang:guard:2" if action == "guard" else wagon
                unit = view["units"][target]
                params = {"target": "F"}
                if action == "reroute":
                    quote = session.forecast("mabang", wagon, "C", delivery=True, entrance="T-C")
                    params = {"route": quote["route"]}
                session.submit("mabang", "player", Command(
                    command_id="decision", controller_epoch=view["control"]["mabang"]["epoch"],
                    object_id=target, action=action, parameters=params, if_version=unit["version"],
                    replaces=unit["job"]["command_id"] if unit["job"] else "",
                ))
            session.set_clock(False)
            if active_opponents:
                Competition(session).advance(900 - started)
            else:
                session.advance(900 - started)
        replay = Replay.read(path)
        facts = [e for e in replay.saved.events if e.data.get("order") == "order:1"
                 and e.kind in {"order.delivered", "order.expired"}]
        fact, = facts
        branches[action] = {"result": fact.kind, "second": fact.second, "receipt": fact.id,
                            "entrance": fact.data.get("entrance"), "grain_delivered": fact.data.get("grain", 0),
                            "cargo_after": replay.saved.squads[wagon].cargo,
                            "reserve_guard_node": replay.saved.squads["mabang:guard:2"].node,
                            "quote": quote, "save": path.name,
                            "replay": replay.verify()}
    return {"opening": opening, "opponents": "rules" if active_opponents else "fixed", "start_second": started, "order": "order:1",
            "deadline": initial_view["orders"]["order:1"]["deadline"], "branches": branches,
            "distinct_results": len({(b["result"], b["entrance"], b["reserve_guard_node"]) for b in branches.values()})}


def compare_followup(detour: Path, directory: Path, started: int) -> dict:
    """Continue the actual detour until ten normal-speed minutes after takeover."""
    source = Replay.read(detour)
    guard, worker = "mabang:guard:1", "mabang:worker:1"
    meal = next(e for e in source.saved.events if e.second > started and e.kind == "guard.ration"
                and e.data["unit"] == guard)
    through = started + round(600 * source.scenario.seconds_per_wall_second)
    branches = {}
    directory.mkdir(parents=True, exist_ok=False)
    for action in ("wait", "haul", "collect"):
        save = directory / f"{action}.sqlite"
        source.fork(meal.second, save)
        with closing(Session(source.scenario, save)) as session:
            view = session.view("mabang")
            crew = view["units"][worker]
            home = view["factions"]["mabang"]["home"]
            if action != "wait":
                params = {"target": home, "resource": "grain", "repeat": True}
                if action == "haul":
                    params = {"source": home, "target": view["units"][guard]["node"], "resource": "grain",
                              "amount": 1, "recipient": guard, "return_node": home}
                session.submit("mabang", "player", Command(
                    command_id="frontier-meal", controller_epoch=view["control"]["mabang"]["epoch"],
                    object_id=worker, action=action, parameters=params, if_version=crew["version"],
                ))
            Competition(session).advance(through - meal.second)
            stock = session.game.economy.stock("mabang", home, "grain")
        replay = Replay.read(save)
        events = [e for e in replay.saved.events if e.id > meal.id]
        next_meal = next(e for e in events if e.data.get("unit") == guard and e.kind in {"guard.ration", "guard.hungry"})
        delivery = next(e for e in events if e.kind == "order.delivered" and e.data["order"] == "order:1")
        branches[action] = {
            "save": save.name, "meal": {"result": next_meal.kind, "second": next_meal.second,
                                        "receipt": next_meal.id, "supplies": next_meal.data.get("supply_arrivals", [])},
            "home_grain": stock, "delivery": {"second": delivery.second, "receipt": delivery.id},
            "replay": replay.verify(),
        }
    return {"source": detour.name, "takeover_second": started, "choice_second": meal.second,
            "trigger_receipt": meal.id, "through_second": through, "normal_speed_seconds": 600,
            "opponents": "rules", "branches": branches}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New directory for the opening comparisons and their report")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    openings = ("west_relief", "east_detour")
    fixed = [compare_opening(args.output / "fixed" / name, name) for name in openings]
    live = [compare_opening(args.output / "rules" / name, name, active_opponents=True) for name in openings]
    report = {
        "fixed_opponent_decisions_with_verified_difference": sum(row["distinct_results"] >= 2 for row in fixed),
        "live_opponent_decisions_with_verified_difference": sum(row["distinct_results"] >= 2 for row in live),
        "openings": fixed + live,
        "after_detour": compare_followup(args.output / "rules/east_detour/reroute.sqlite",
                                         args.output / "after-detour", live[1]["start_second"]),
    }
    (args.output / "comparison.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(args.output / "comparison.json")
