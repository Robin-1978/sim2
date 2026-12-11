"""Sample 100 seeded player command schedules across the two authored ten-minute slices."""

import argparse
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from itertools import product
from pathlib import Path
from random import Random

from check_three_banners_tea_fair import FACTION, GUARD, WAGON, WORKER, order
from sim2.bridge.rts.competition import Competition
from sim2.bridge.rts.openings import create_opening
from sim2.platform.rts.engine import Game
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from worlds import world_path


def trial(job):
    opening, seed, path, trace = job
    replay = Replay.read(path)
    if trace:
        replay.fork(replay.saved.second, trace)
        session = Session(replay.scenario, trace)
    else:
        session = Session(replay.scenario, None)
        session.game = Game(replay.scenario, replay.saved)
    with closing(session):
        result = play_slice(session, opening, seed, verify_recovery=bool(trace))
    if trace:
        result.update(save=str(trace), replay=Replay.read(trace).verify())
    return result


def recover_blocked_load(session, resolved, since):
    """Find a constructive recovery after the slice, using the same slot and load."""
    if resolved.kind == "order.delivered":
        return {"status": "recovered", "kind": resolved.kind, "receipt": resolved.id, "second": resolved.second}
    game = session.game
    relief = next((e for e in game.state.events if e.second >= since and e.kind == "haul.delivered"
                   and e.data.get("unit") == WAGON and e.data.get("resource") == "grain"), None)
    if relief:
        return {"status": "recovered", "kind": relief.kind, "receipt": relief.id, "second": relief.second}
    view = session.view(FACTION)
    wagon = view["units"][WAGON]
    grain = wagon["cargo"].get("grain", 0)
    if not grain:
        return {"status": "needs_review", "reason": "retained_load_unavailable"}
    home = view["factions"][FACTION]["home"]
    next_node = wagon["leg"]["destination"] if wagon["leg"] else wagon["node"]
    if next_node == home:
        ticket = order(session, WAGON, "unload", resource="grain", amount=grain)
    else:
        ticket = order(session, WAGON, "haul", source=next_node, target=home, amount=grain,
                       already_loaded=True, resource="grain")
    Competition(session).advance(view["season_end"] - view["world_second"])
    receipt = session.game.state.receipts[game.key(FACTION, ticket)]
    salvaged = next((e for e in session.game.state.events if e.second > view["world_second"]
                     and e.kind == "cargo.unload" and e.data.get("unit") == WAGON
                     and e.data.get("node") == home and e.data.get("resource") == "grain"), None)
    if salvaged and receipt.status == "accepted":
        return {"status": "recovered", "kind": salvaged.kind, "receipt": salvaged.id,
                "second": salvaged.second, "command": receipt.evidence}
    return {"status": "needs_review", "reason": receipt.reason or "no_home_unload_before_close",
            "command": receipt.evidence}


def play_slice(session, opening, seed, *, verify_recovery=False):
    random = Random(seed)
    game = session.game
    run = Competition(session)
    start = game.state.second
    stop = start + 720
    intent = seed % 3
    tasks = []
    # Response latency and the available market budget vary within each intention.
    if intent == 0:
        tasks.append((start + random.randint(1, 225), "relieve", None))
    if intent == 1:
        tasks.append((start + random.randint(1, 65), "detour", None))
    if intent == 2:
        tasks.append((start + random.randint(5, 65), "supply", None))
        tasks.append((873, "salvage", None))
    for i, lot in enumerate(game.state.fair.schedule.lots):
        tasks.append((start + lot.at + random.randrange(0, lot.window + 7), "fair", f"lot-{i+1}"))
    bids = []
    session.set_clock(False)
    for at, action, target in sorted(tasks):
        if at >= stop:
            break
        run.advance(at - game.state.second)
        if action == "relieve":
            order(session, "mabang:guard:2", "guard", target="F")
        elif action == "detour":
            quote = session.forecast(FACTION, WAGON, "C", delivery=True, entrance="T-C")
            if quote["reachable"]:
                order(session, WAGON, "reroute", route=quote["route"])
            else:
                order(session, WORKER, "haul", source="M", target="T", amount=1,
                      resource="wood", project="beacon", build_after_funding=True)
        elif action == "supply":
            order(session, WORKER, "haul", source="M", target="F", resource="grain",
                  amount=1, recipient=GUARD)
        elif action == "salvage":
            if game.state.orders["order:1"].state == "expired" and game.state.squads[WAGON].cargo.get("grain"):
                order(session, WAGON, "haul", source="C", target="F", resource="grain",
                      amount=1, already_loaded=True, recipient=GUARD)
        else:
            offered = next((lot for lot in game.fair.view(FACTION)["lots"] if lot["id"] == target), None)
            if offered:
                available = [key for key, bid in offered["bids"].items() if bid["available"]]
                selected = random.choice(available)
                bids.append(order(session, target, "take_consignment", bid=selected))
    run.advance(stop - game.state.second)
    game.materials.validate()
    events = [e for e in game.state.events if e.second > start]
    resolved, = [e for e in events if e.data.get("order") == "order:1"
                 and e.kind in {"order.delivered", "order.expired"}]
    result = {"opening": opening, "seed": seed, "start": start, "end": game.state.second,
            "first_order": resolved.kind, "entrance": resolved.data.get("entrance"), "resolved": resolved.second,
            "guard_ate_a_shipment": any(e.kind == "guard.ration" and e.data["unit"] == GUARD
                                        and e.data["supply_arrivals"] for e in events),
            "applied_bids": sum(game.state.receipts[game.key(FACTION, ticket)].status == "accepted" for ticket in bids),
            "camp_stock": dict(game.state.stocks["M"][FACTION]),
            "orders": [(e.second, e.data["action"], e.data["object"], e.data["parameters"])
                       for e in events if e.kind == "command.accepted" and e.data["source"] == "player"]}
    if verify_recovery:
        observation = next(e for e in reversed(game.state.events) if e.kind == "road.waiting"
                           and e.data.get("order") == "order:1" and e.data.get("reason") == "gate_contested"
                           and e.second <= start)
        result["obstruction"] = observation.id
        result["recovery"] = recover_blocked_load(session, resolved, start)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--seed-start", type=int, default=0)
    parser.add_argument("--per-opening", type=int, default=50)
    parser.add_argument("--verify-recovery", action="store_true", help="record a replay and a recovery witness for each blocked start")
    args = parser.parse_args()
    if args.per_opening < 1:
        parser.error("--per-opening must be positive")
    args.output.mkdir(parents=True, exist_ok=False)
    names = ("west_relief", "east_detour")
    for name in names:
        create_opening(world_path("three_banners_tea_pass"), name, args.output / f"{name}.sqlite", scoring="valley")
    seeds = range(args.seed_start, args.seed_start + args.per_opening)
    jobs = [(name, seed, args.output / f"{name}.sqlite",
             args.output / "traces" / f"{name}-{seed}.sqlite" if args.verify_recovery else None)
            for name, seed in product(names, seeds)]
    with ProcessPoolExecutor(args.workers) as pool:
        rows = list(pool.map(trial, jobs))
    outcomes = Counter((r["opening"], r["entrance"] or "expired", r["guard_ate_a_shipment"]) for r in rows)
    counts = [{"opening": k[0], "route": k[1], "frontline_meal": k[2], "runs": n} for k, n in sorted(outcomes.items())]
    result = {"outcomes": counts, "runs": rows}
    if args.verify_recovery:
        statuses = Counter(row["recovery"]["status"] for row in rows)
        result["recovery"] = {"entered_obstruction": len(rows), "witnessed_recoveries": statuses["recovered"],
                              "unresolved": statuses["needs_review"]}
    (args.output / "results.json").write_text(json.dumps(result, ensure_ascii=False) + "\n")
    print(counts)
