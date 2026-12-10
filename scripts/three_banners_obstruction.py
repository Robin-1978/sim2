"""Run the same two loads with a confirmed detour and with the original route."""

from __future__ import annotations

from collections import deque
from contextlib import closing
from functools import partial
from pathlib import Path

from sim2.bridge.rts.competition import Competition
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session

from three_banners_recovery import order
from three_banners_rights import at


EDGE = "F-C"
DETOUR = ["W-F", "W-T", "T-C"]
RIVER_WAGON, DETOUR_WAGON = "mabang:wagon:1", "lantern:wagon:1"
CLOSE, REOPEN = 631, 1170
issue = partial(order, prefix="obstruction")


def stage_obstruction(session: Session) -> None:
    session.set_clock(False)
    issue(session, "mabang", "move", RIVER_WAGON, target="F")
    issue(session, "lantern", "load", DETOUR_WAGON, resource="grain", amount=2)
    issue(session, "lantern", "haul", "lantern:worker:1", source="L", target="T", resource="wood", amount=1)
    at(session, 61)
    issue(session, "lantern", "move", DETOUR_WAGON, target="F")
    at(session, 300)
    issue(session, "lantern", "build", "lantern:worker:1", project="beacon")
    at(session, 600)
    issue(session, "mabang", "claim", RIVER_WAGON, order="order:1", route=[EDGE], return_node="")
    at(session, 601)
    issue(session, "lantern", "claim", DETOUR_WAGON, order="order:2", route=[EDGE], return_node="")
    at(session, 615)
    session.set_clock(True)
    view = session.view("lantern")
    assert view["projects"]["beacon"]["state"] == "open"
    assert view["units"][RIVER_WAGON]["leg"]["entered"] == 601
    assert view["units"][DETOUR_WAGON]["queued_edge"] == EDGE


class ObstructionRun(Competition):
    def __init__(self, session: Session):
        super().__init__(session, rules_enabled=False)
        self.changes = deque(((CLOSE, True), (REOPEN, False)))

    def advance(self, seconds: int) -> int:
        current = self.session.clock()["world_second"]
        target = current + seconds
        while self.changes and self.changes[0][0] <= target:
            second, closed = self.changes[0]
            current = super().advance(second - current)
            if current < second or self.session.clock()["paused"]:
                return current
            self.session.set_road_obstruction(EDGE, closed)
            self.changes.popleft()
        return super().advance(target - current)


def obstruction_evidence(session: Session) -> dict:
    events = session.game.state.events
    closed, = [event for event in events if event.kind == "road.obstructed"]
    reopened, = [event for event in events if event.kind == "road.reopened"]
    stopped, = [event for event in events if event.kind == "road.travel_suspended"]
    resumed, = [event for event in events if event.kind == "road.travel_resumed"]
    river, = [event for event in events if event.kind == "road.passed" and event.data["edge"] == EDGE]
    planned, = [event for event in events if event.kind == "command.accepted" and event.data["action"] == "reroute"]
    assert closed.second == stopped.second == CLOSE and stopped.data["cause"] == closed.id
    assert reopened.second == resumed.second == REOPEN and resumed.data["cause"] == reopened.id
    assert stopped.data["unit"] == resumed.data["unit"] == RIVER_WAGON
    assert river.data["entered"] == 601 and river.second == resumed.data["arrives"] == 1260
    assert CLOSE <= planned.second < REOPEN and planned.data["parameters"]["route"] == DETOUR
    view = session.view("lantern")
    detour = session.evidence("lantern", view["orders"]["order:2"]["manifest"])
    legs = [session.evidence("lantern", receipt)["data"]["edge"]
            for receipt in detour["data"]["batches"][0]["receipts"]
            if session.game.event(receipt).kind == "road.passed"]
    assert legs[-3:] == DETOUR
    assert view["orders"]["order:2"]["delivered"] <= view["orders"]["order:2"]["deadline"]
    assert view["orders"]["order:1"]["delivered"] == 1320
    assert view["units"][DETOUR_WAGON]["cargo"] == {"wood": 1}
    return {"closed": {"second": CLOSE, "receipt": closed.id, "remaining": stopped.data["remaining"]},
            "reopened": {"second": REOPEN, "receipt": reopened.id}, "original_passage": river.id,
            "detour": {"receipt": planned.id, "manifest": detour["id"], "roads": DETOUR,
                       "delivered": view["orders"]["order:2"]["delivered"]}}


def without_detour(replay: Replay, destination: Path) -> dict:
    detour, = [entry for entry in replay.inputs if entry.action == "commands"
               and any(command["action"] == "reroute" for command in entry.arguments["commands"])]
    replay.fork(detour.second, destination, after_input=detour.sequence - 1)
    with closing(Session(replay.scenario, destination)) as session:
        for entry in replay.inputs[detour.sequence:]:
            at(session, entry.second)
            if entry.action == "road_condition":
                session.set_road_obstruction(**entry.arguments)
            elif entry.action == "clock":
                session.set_clock(**entry.arguments)
            else:
                assert entry.action == "take_control"
                session.take_control(**entry.arguments)
        session.set_clock(False)
        at(session, max(session.clock()["world_second"], 1380))
        view = session.view("lantern")
        wagon, order = view["units"][DETOUR_WAGON], view["orders"]["order:2"]
        expired, = [event for event in session.game.state.events
                    if event.kind == "order.expired" and event.data["order"] == order["id"]]
        assert order["state"] == "expired" and not order["manifest"]
        assert wagon["node"] == "C" and wagon["cargo"] == {"grain": 2}
        assert view["orders"]["order:1"]["delivered"] == 1320
    return {"expired": expired.second, "receipt": expired.id, "retained": wagon["cargo"],
            "replay": Replay.read(destination).verify()}
