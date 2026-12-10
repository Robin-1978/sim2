"""Replayable three-season engineering victory and a one-route counterfactual."""

import argparse
import json
from contextlib import closing
from pathlib import Path

from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command
from sim2.world.rts.scenario import Scenario


def order(session: Session, owner: str, action: str, object_id: str, **parameters):
    game = session.game
    unit = game.state.squads.get(object_id)
    job = (unit.replacement or unit.job) if unit else None
    control = game.state.control[owner]
    command = Command(command_id=f"civic-{len(game.state.requests)}", action=action, object_id=object_id,
                      controller_epoch=control.epoch, if_version=unit.version if unit else None,
                      replaces=job.command_id if job else "", parameters=parameters)
    session.submit(owner, control.kind, command)
    session.advance(1)
    receipt = game.state.receipts[game.key(owner, command.command_id)]
    assert receipt.status == "accepted", (command, receipt)
    return receipt


def at(session: Session, second: int) -> None:
    assert session.advance(second - session.game.state.second) == second


def run_branches(valley: Scenario, output: Path) -> dict:
    """Keep the commands fixed across the fork except for the timber carrier's route."""
    result = {}
    fork = output / "fork.sqlite"
    m_food, m_guard = "mabang:wagon:1", "mabang:guard:1"
    s_food, s_wood, s_guard = "stone:wagon:1", "stone:worker:1", "stone:guard:1"
    lantern = "lantern:worker:1"
    main = output / "main.sqlite"
    if main.exists() or fork.exists():
        raise FileExistsError("Use a fresh output directory for the campaign and its fork")
    with closing(Session(valley, main)) as session:
        session.set_clock(False)
        order(session, "lantern", "invest", "beacon", wood=1)
        order(session, "lantern", "haul", lantern, source="L", target="T", project="beacon",
              resource="wood", amount=1, build_after_funding=True)
        order(session, "mabang", "move", m_food, target="C", route=(["M-F"] if "M-F" in valley.edges else ["M-W", "W-F"]) + ["F-C"])
        order(session, "stone", "load", s_wood, resource="wood")
        order(session, "stone", "load", s_food, resource="grain")
        at(session, 67)
        order(session, "stone", "move", s_wood, target="C", route=["S-W", "W-F", "F-C"])
        order(session, "stone", "move", s_food, target="C", route=["S-W", "W-F", "F-C"])
        at(session, 500)
        order(session, "mabang", "unload", m_food, resource="grain", amount=2)
        at(session, 605)
        guard_post = "W" if "M-F" in valley.edges else "T"
        food_route = ["T-C", "W-T"] if guard_post == "W" else ["T-C"]
        order(session, "mabang", "guard", m_guard, target=guard_post)
        at(session, 800)
        order(session, "stone", "unload", s_wood, resource="wood")
        order(session, "mabang", "load", m_food, resource="grain")
        at(session, 865)
        order(session, "stone", "load", s_wood, resource="wood")
        at(session, 930)
        assert session.game.works.state["facilities"]["T-C"]["steward"] == "lantern"
        session.save_copy(fork)
    for path, route, winner in [(main, ["T-C"], True), (fork, ["F-C", "W-F", "W-T"], False)]:
        with closing(Session(valley, path)) as session:
            order(session, "mabang", "move", m_food, target=guard_post, route=food_route)
            order(session, "stone", "move", s_wood, target="T", route=route)
            at(session, 1250)
            order(session, "mabang", "transfer", m_food, resource="grain", recipient=m_guard)
            at(session, 1330)
            order(session, "stone", "guard", s_guard, target="T")
            if guard_post == "T":
                order(session, "mabang", "guard", m_guard, target="W")
            at(session, 1420)
            order(session, "stone", "unload", s_wood, resource="wood")
            at(session, 1700)
            order(session, "stone", "depot", s_wood, target="T")
            order(session, "mabang", "move", m_food, target="C", route=list(reversed(food_route)))
            at(session, 2020)
            order(session, "mabang", "load", m_food, resource="grain")
            at(session, 2160)
            assert session.game.state.outposts["T"] == "stone"
            assert session.game.state.books[-1]["works_result"]["scores"]["lantern"] == (2 if winner else 0)
            session.next_season()
            session.set_clock(False)
            order(session, "lantern", "inspect", lantern, edge="T-C")
            if guard_post == "T":
                order(session, "mabang", "guard", m_guard, target="T")
            at(session, 2222)
            order(session, "mabang", "move", m_food, target=guard_post, route=food_route)
            order(session, "stone", "move", s_food, target="T", route=["T-C"])
            at(session, 2650)
            order(session, "mabang", "transfer", m_food, resource="grain", recipient=m_guard)
            order(session, "stone", "transfer", s_food, resource="grain", recipient=s_guard)
            at(session, 4320)
            assert session.game.state.books[-1]["works_result"]["scores"]["lantern"] == 2
            session.next_season()
            session.set_clock(False)
            at(session, 6480)
            assert session.game.state.books[-1]["campaign"] == (["lantern"] if winner else [])
            assert not any(event.kind == "order.delivered" for event in session.game.state.events)
            public = [e for e in session.game.state.events if e.kind == "works.benefit"]
            assert all(set(e.data) == {"season", "edge", "beneficiary", "steward", "category"} for e in public)
            result[path.stem] = {"save": path.name, "champions": session.game.state.books[-1]["campaign"],
                                 "orders_delivered": 0, "books": [b["honors"] for b in session.game.state.books],
                                 "benefits": [dict(receipt=e.id, **e.data) for e in public]}
        result[path.stem]["replay"] = Replay.read(path).verify()
    return result

def run_maintenance(valley: Scenario, campaign: Path, destination: Path) -> dict:
    """Fork the northern town warehouse. One outpost and three rations produce four uses of the beacon."""
    destination.mkdir(parents=True, exist_ok=True)
    pending = destination / "pending.sqlite"
    Replay.read(campaign).fork(929, pending)
    m_food, m_guard = "mabang:wagon:1", "mabang:guard:1"
    s_food, s_guard, s_wood = "stone:wagon:1", "stone:guard:1", "stone:worker:1"
    with closing(Session(valley, pending)) as session:
        order(session, "mabang", "load", m_food, resource="grain")
        order(session, "lantern", "haul", "lantern:wagon:1", source="L", target="T", resource="wood")
        order(session, "stone", "move", s_wood, target="T", route=["T-C"])
        order(session, "stone", "move", s_food, target="T", route=["T-C"])
        at(session, 992)
        order(session, "mabang", "move", m_food, target="W", route=["T-C", "W-T"])
        at(session, 1240)
        order(session, "stone", "guard", s_guard, target="T")
        order(session, "stone", "unload", s_wood, resource="wood")
        at(session, 1510)
        order(session, "stone", "transfer", s_food, recipient=s_guard, resource="grain")
        at(session, 1580)
        order(session, "stone", "haul", s_food, source="S", target="T", resource="wood", amount=1)
        order(session, "stone", "depot", s_wood, target="T")
        at(session, 1650)
        order(session, "mabang", "transfer", m_food, recipient=m_guard, resource="grain", amount=2)
        at(session, 2160)
        book = session.game.state.books[-1]
        assert book["works_result"]["usage"]["T-C"] == {"stone": 2, "mabang": 2}
        assert book["works_result"]["next_wear"] == "T-C"
        session.next_season()
    return maintenance_branches(valley, pending)


def maintenance_branches(valley: Scenario, pending: Path) -> dict:
    outcomes = {"pending": Replay.read(pending).verify()}
    for label, side in [("unrepaired", ""), ("steward", "lantern"), ("successor", "stone")]:
        path = pending.parent / (label + ".sqlite")
        with closing(Session(valley, pending)) as start:
            start.save_copy(path)
        with closing(Session(valley, path)) as session:
            session.set_clock(False)
            wagon = "stone:wagon:1"
            order(session, "stone", "move", wagon, target="C", route=["T-C"])
            loaded_at = session.game.state.second
            if side:
                order(session, side, "maintain", f"{side}:worker:1", edge="T-C")
            at(session, loaded_at + 240)
            assert session.game.state.squads[wagon].node == "C"
            order(session, "stone", "move", wagon, target="T", route=["T-C"])
            at(session, loaded_at + 481)
            visits = [e for e in session.game.state.events if e.kind == "road.passed" and e.season == 2
                      and e.data["unit"] == wagon and e.data["edge"] == "T-C"]
            durations = [e.second - e.data["entered"] for e in visits]
            assert durations == [240, 180 if side else 240]
            facility = session.game.works.state["facilities"]["T-C"]
            assert (facility["steward"], facility["worn"]) == (side or "lantern", not side)
            outcomes[label] = {"save": path.name, "durations": durations, "steward": facility["steward"],
                               "version": facility["version"], "worn": facility["worn"],
                               "wood_remaining": {f: session.game.economy.stock(f, "T", "wood")
                                                  for f in ("stone", "lantern")}}
        outcomes[label]["replay"] = Replay.read(path).verify()
    return outcomes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--world", default="three_banners")
    parser.add_argument("--maintenance", action="store_true", help="also run the northern maintenance forks")
    args = parser.parse_args()
    if args.maintenance and args.world != "three_banners":
        parser.error("--maintenance uses the northern valley checkpoint")
    scenario = Scenario.from_package(Path(__file__).resolve().parents[1] / "worlds" / args.world, scoring="valley")
    args.output.mkdir(parents=True, exist_ok=True)
    report = run_branches(scenario, args.output)
    if args.maintenance:
        report["maintenance"] = run_maintenance(scenario, args.output / "main.sqlite", args.output / "maintenance")
    (args.output / "results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
