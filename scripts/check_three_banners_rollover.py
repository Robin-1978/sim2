"""Compare a twice-opened desktop save with the same orders in one live Platform instance."""

from __future__ import annotations

import argparse
import json
import os
import selectors
import signal
import sys
from contextlib import closing, contextmanager
from functools import partial
from pathlib import Path
from subprocess import PIPE, Popen, TimeoutExpired, run
from tempfile import TemporaryDirectory
from typing import Iterator

from worlds import world_path

from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command, Match
from sim2.world.rts.scenario import Scenario

from three_banners_recovery import order


MABANG, STONE, LANTERN = "mabang", "stone", "lantern"
FREIGHT, QUEUE, GUARD = "stone:wagon:1", "lantern:wagon:1", "mabang:guard:1"
ENTRY = "F-C"
CHECKPOINT = 2158
issue = partial(order, prefix="season-handoff")


def at(session: Session, second: int) -> None:
    assert session.advance(second - session.clock()["world_second"]) == second


def stage_boundary(session: Session) -> None:
    session.set_clock(False)
    river = ["M-F", ENTRY]
    issue(session, MABANG, "claim", "mabang:wagon:1", order="order:1", route=river, return_node="M")
    issue(session, MABANG, "haul", "mabang:worker:1", source="M", target="F", resource="wood", amount=1)
    issue(session, LANTERN, "haul", "lantern:worker:1", source="L", target="T", resource="wood", amount=1)
    issue(session, STONE, "haul", "stone:worker:1", source="W", target="F", resource="wood", amount=1)
    issue(session, STONE, "load", FREIGHT, resource="grain", amount=2)
    issue(session, LANTERN, "load", QUEUE, resource="grain", amount=2)
    at(session, 310)
    issue(session, MABANG, "haul", "mabang:worker:1", source="M", target="F", resource="wood", amount=1)
    issue(session, LANTERN, "haul", "lantern:worker:1", source="L", target="F", resource="wood", amount=1)
    at(session, 615)
    issue(session, MABANG, "claim", "mabang:wagon:1", order="order:2", route=river, return_node="M")
    at(session, 800)
    issue(session, LANTERN, "move", "lantern:worker:1", target="T")
    at(session, 1675)
    issue(session, LANTERN, "move", QUEUE, target="F")
    at(session, 1684)
    issue(session, MABANG, "guard", GUARD, target="F")
    at(session, 1730)
    issue(session, STONE, "claim", FREIGHT, order="order:3", route=["S-W", "W-F", ENTRY])
    at(session, 1930)
    issue(session, MABANG, "set_gate", ENTRY, mode="closed")
    at(session, 2070)
    issue(session, STONE, "offer_permit", ENTRY, partner=MABANG, duration=108, units=[FREIGHT])
    issue(session, LANTERN, "build", "lantern:worker:1", project="beacon")
    at(session, 2071)
    issue(session, MABANG, "accept_permit", "permit:1")
    at(session, 2132)
    issue(session, LANTERN, "offer_permit", ENTRY, partner=MABANG, duration=240, units=[QUEUE])
    at(session, 2133)
    issue(session, MABANG, "accept_permit", "permit:2")
    issue(session, LANTERN, "move", QUEUE, target="C", route=[ENTRY])
    at(session, 2148)
    issue(session, STONE, "offer_permit", ENTRY, partner=MABANG, duration=240, direction_from="C", units=[FREIGHT])
    at(session, CHECKPOINT)
    session.take_control(MABANG, "rules")
    session.set_clock(True)
    state = session.game.state
    assert state.squads[FREIGHT].leg.permit == "permit:1" and state.squads[FREIGHT].cargo == {"grain": 2}
    assert state.squads[QUEUE].queued_edge == ENTRY and state.squads[QUEUE].blocked_reason == "busy"
    assert state.squads[GUARD].next_ration == 2165
    assert state.projects["beacon"].progress == 87 and state.projects["beacon"].investment == {LANTERN: 2}
    assert state.permits["permit:3"].state == "offered"
    assert all(p.fee_locked == p.deposit_locked == 1 for p in (state.permits["permit:1"], state.permits["permit:2"]))
    assert state.orders["order:3"].state == "claimed" and state.orders["order:3"].deadline == 2160


@contextmanager
def local_server(path: Path) -> Iterator[str]:
    args = [sys.executable, "-m", "sim2.api.cli", "rts", "--db", str(path), "--port", "0",
            "--no-opponents", "--parent-process", str(os.getpid())]
    with Popen(args, text=True, stdout=PIPE) as service:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(service.stdout, selectors.EVENT_READ)
                if not selector.select(timeout=12):
                    raise RuntimeError("The local world service did not announce its endpoint")
            ready = service.stdout.readline()
            if not ready:
                raise RuntimeError("The local world service exited before accepting connections")
            yield json.loads(ready)["url"]
        finally:
            if service.poll() is None:
                service.send_signal(signal.SIGINT)
                try:
                    service.wait(timeout=8)
                except TimeoutExpired:
                    service.kill()
                    service.wait(timeout=5)


def play_phase(godot: str, url: str, *, reopen: bool, capture: Path | None) -> None:
    prototype = Path(__file__).resolve().parents[1] / "prototypes" / "three_banners"
    launcher = ["xvfb-run", "-a", godot, "--max-fps", "30"] if capture else [godot, "--headless"]
    args = launcher + ["--audio-driver", "Dummy", "--path", str(prototype), "--script", "res://tools/check_rollover.gd",
                       "--", "--server", url]
    if reopen:
        args.append("--reopened")
    if capture:
        capture.parent.mkdir(parents=True, exist_ok=True)
        args.extend(["--capture", str(capture.resolve())])
    run(args, check=True, timeout=58)


def follow_same_inputs(reference: Session, archive: Replay) -> None:
    for entry in archive.inputs[reference.input_cursor:]:
        at(reference, entry.second)
        args = entry.arguments
        if entry.action == "clock":
            reference.set_clock(args["paused"])
        elif entry.action == "next_season":
            reference.next_season()
        else:
            assert entry.action == "commands", entry.action
            reference.submit_many(args["faction"], args["source"],
                                  [Command.model_validate(command) for command in args["commands"]])
    at(reference, archive.saved.second)
    assert reference.game.state == archive.saved


def audit_rollover(ended: Match, resumed: Match) -> dict:
    assert ended.paused and ended.intermission and ended.second == 2160
    assert ended.books[0]["winner"] == MABANG
    assert ended.orders["order:3"].state == "expired"
    assert ended.squads[FREIGHT].order_id == "" and ended.squads[FREIGHT].cargo == {"grain": 2}
    assert ended.squads[FREIGHT].leg.arrives == 2192 and ended.squads[QUEUE].queued_edge == ENTRY
    assert ended.projects["beacon"].progress == 89 and ended.projects["beacon"].state == "building"
    assert ended.permits["permit:3"].state == "offered"
    assert ended.permits["permit:1"].fee_locked == ended.permits["permit:1"].deposit_locked == 1
    assert ended.market_reserve == 4
    assert resumed.control == ended.control and resumed.squads[FREIGHT].cargo == {"grain": 2}
    assert resumed.season == 2 and resumed.squads[FREIGHT].node == "C"
    assert resumed.stocks["F"][MABANG]["wood"] == 4
    expected = {
        "ration": ("guard.ration", GUARD), "unfunded_ration": ("guard.hungry", GUARD),
        "continuing_passage": ("road.passed", FREIGHT), "waiting_wagon": ("road.entered", QUEUE),
        "opened_beacon": ("project.opened", "beacon"), "expired_permit": ("agreement.expired", "permit:1"),
        "paid_permit": ("agreement.paid", "permit:1"), "countered_offer": ("agreement.countered", "permit:3"),
    }
    results = {}
    for label, (kind, object_id) in expected.items():
        fact, = [event for event in resumed.events if event.season == 2 and event.kind == kind and
                 object_id in (event.data.get("unit"), event.data.get("project"), event.data.get("permit"))]
        results[label] = {"id": fact.id, "second": fact.second}
    assert results["ration"]["second"] == 2165 and results["unfunded_ration"]["second"] == 2405
    assert results["expired_permit"]["second"] == 2180 and results["paid_permit"]["second"] == 2192
    assert results["waiting_wagon"]["second"] == results["continuing_passage"]["second"] == 2192
    assert results["opened_beacon"]["second"] == 2251
    invite = resumed.orders["order:5"]
    assert (invite.exclusive_for, invite.exclusive_until, invite.state, invite.delivered) == (
        MABANG, 2280, "delivered", 2701,
    )
    delivered = resumed.events[invite.receipt - 1]
    assert delivered.season == 2 and delivered.data["entrance"] == "T-C"
    return {**results, "winner": ended.books[0]["winner"],
            "new_order": {"id": invite.id, "delivery": invite.receipt, "second": invite.delivered,
                          "invite_until": invite.exclusive_until}}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--godot", required=True)
    parser.add_argument("--season-boundary", action="store_true")
    parser.add_argument("--trace", type=Path)
    parser.add_argument("--capture", type=Path)
    args = parser.parse_args()
    base = Scenario.from_package(world_path("three_banners"))
    scenario = base.model_copy(update={"seconds_per_wall_second": 24.0})
    with TemporaryDirectory(prefix="night-roads-rollover-") as folder:
        path = Path(folder)
        live, disk = path / "continuous.sqlite3", path / "reopened.sqlite3"
        with closing(Session(scenario, live)) as reference:
            stage_boundary(reference)
            reference.save_copy(disk)
            closing_capture = (args.capture.with_name(args.capture.stem + "-closed.png") if args.capture else None)
            with local_server(disk) as url:
                play_phase(args.godot, url, reopen=False, capture=closing_capture)
            closed = Replay.read(disk)
            for faction, control in closed.saved.control.items():
                previous = reference.game.state.control[faction]
                assert (control.kind, control.epoch) == (previous.kind, previous.epoch)
            with local_server(disk) as url:
                play_phase(args.godot, url, reopen=True, capture=args.capture)
            reopened = Replay.read(disk)
            follow_same_inputs(reference, reopened)
            recorded = Replay.read(live).verify()
            assert recorded == reopened.verify()
            report = {**audit_rollover(closed.saved, reopened.saved), "checkpoint": CHECKPOINT,
                      "closed": closed.verify(), "reopened": recorded, "same_state_and_events": True}
            if args.trace:
                args.trace.parent.mkdir(parents=True, exist_ok=True)
                reference.save_copy(args.trace.with_name(args.trace.stem + "-continuous.sqlite3"))
                with closing(Session(scenario, disk)) as played:
                    played.save_copy(args.trace.with_suffix(".sqlite3"))
                args.trace.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
            print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
