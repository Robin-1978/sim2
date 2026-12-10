"""Controlled rival orders and evidence for the desktop ridge-growth scenario."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import closing, contextmanager
from functools import partial
from pathlib import Path

from sim2.bridge.rts.competition import Competition
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command

from three_banners_recovery import order
from three_banners_rights import at


RIVER = "F-C"
RIDGE = ["W-R", "R-C"]
STONE_WAGON = "stone:wagon:1"
STONE_WORKER = "stone:worker:1"
LANTERN_WAGON = "lantern:wagon:1"
RIVER_GUARD = "mabang:guard:1"
issue = partial(order, prefix="ridge-growth")


class RidgeRivals(Competition):
    def __init__(self, session: Session):
        super().__init__(session, rules_enabled=False)
        issue(session, "mabang", "guard", RIVER_GUARD, target="F")
        issue(session, "mabang", "collect", "mabang:worker:1", target="M",
              resource="grain", repeat=True, until_stock=10)
        self.lantern_dispatched = False
        self.river_closed = False

    def _run_rules(self, second: int) -> None:
        if second == self.last_rules:
            return
        self.last_rules = second
        if second >= 72 and not self.lantern_dispatched:
            issue(self.session, "lantern", "claim", LANTERN_WAGON, order="order:2", route=["L-F", RIVER])
            self.lantern_dispatched = True
        if self.river_closed or self.session.view("mabang")["nodes"]["F"]["controller"] != "mabang":
            return
        issue(self.session, "mabang", "set_gate", RIVER, mode="closed")
        issue(self.session, "mabang", "haul", "mabang:wagon:1", source="M", target="F",
              resource="grain", amount=2, recipient=RIVER_GUARD, already_loaded=True, repeat=True, return_node="M")
        self.river_closed = True


class RidgeTrafficRivals(Competition):
    def __init__(self, session: Session):
        super().__init__(session, rules_enabled=False)
        issue(session, "lantern", "move", LANTERN_WAGON, target="R")
        issue(session, "lantern", "haul", "lantern:worker:1", source="L", target="R", resource="wood", amount=1)
        self.dispatched = False
        self.invested = False

    def _run_rules(self, second: int) -> None:
        if second == self.last_rules or second < self.session.scenario.season_seconds:
            return
        self.last_rules = second
        view = self.session.view("lantern")
        wagon, project = view["units"][LANTERN_WAGON], view["projects"]["passing_bay"]
        if not self.dispatched and wagon["node"] == "R" and wagon["leg"] is None and any(
                entry["faction"] == "stone" and entry["state"] == "claimed" for entry in view["orders"].values()):
            available = next((entry for entry in view["orders"].values() if entry["state"] == "open"
                              and not entry.get("claim_blocker")), None)
            if available:
                issue(self.session, "lantern", "claim", LANTERN_WAGON, order=available["id"], route=["R-C"],
                      return_node="")
                self.dispatched = True
        if (not self.invested and project["state"] == "approved"
                and project["funding"]["available_local_wood"] >= 1):
            issue(self.session, "lantern", "invest", "passing_bay", wood=1)
            self.invested = True


def ridge_evidence(session: Session) -> dict:
    game = session.game
    project = game.state.projects["ridge"]
    issue_event = game.event(project.issue_receipt)
    sources = [game.event(receipt) for receipt in issue_event.data["evidence"]]
    assert {event.data["order"] for event in sources} == {"order:1", "order:2"}
    assert {event.data["unit"] for event in sources} == {STONE_WAGON, LANTERN_WAGON}
    assert all(event.kind == "world.transport_pressure" and event.data["edge"] == RIVER
               and event.data["reason"] == "permit_required" and event.data["wait"] >= 120 for event in sources)
    events = game.state.events
    approved, = [event for event in events if event.kind == "project.approved" and event.data["project"] == "ridge"]
    assert approved.data["issue"] == issue_event.id
    built = game.event(project.built_receipt)
    assert built.data["investors"] == {"stone": 3} and built.data["work"] == 240
    adoption = game.event(project.adopted_receipt)
    delivered = game.event(adoption.data["delivery"])
    assert delivered.data["unit"] == STONE_WAGON and delivered.data["grain"] == 2
    assert delivered.data["order"] not in {"order:1", "order:2"} and delivered.season == 1
    assert [game.event(id_).data["edge"] for id_ in adoption.data["passages"]] == RIDGE
    assert built.id < delivered.id < adoption.id
    player_actions = [event for event in events if event.kind == "command.accepted" and event.data["source"] == "player"]
    assert {"collect", "claim", "invest", "survey", "build"} <= {event.data["action"] for event in player_actions}
    return {
        "issue": issue_event.model_dump(), "pressure": [event.model_dump() for event in sources],
        "approval": approved.model_dump(), "opened": built.model_dump(),
        "delivery": delivered.model_dump(), "adoption": adoption.model_dump(),
    }


@contextmanager
def without_construction(replay: Replay, destination: Path, project: str) -> Iterator[Session]:
    build, = [(index, entry) for index, entry in enumerate(replay.inputs) if entry.action == "commands"
              and any(command["action"] == "build" and command["parameters"].get("project") == project
                      for command in entry.arguments["commands"])]
    index, entry = build
    assert len(entry.arguments["commands"]) == 1
    replay.fork(entry.second, destination, after_input=index)
    with closing(Session(replay.scenario, destination)) as session:
        for entry in replay.inputs[index + 1:]:
            at(session, entry.second)
            args = entry.arguments
            if entry.action == "commands":
                commands = [Command.model_validate(command) for command in args["commands"]]
                session.submit_many(args["faction"], args["source"], commands)
            elif entry.action == "clock":
                session.set_clock(**args)
            else:
                assert entry.action == "take_control"
                session.take_control(**args)
        at(session, replay.saved.second)
        yield session


def without_ridge_construction(replay: Replay, destination: Path, delivered: dict) -> dict:
    attempt, = [event.data["command"] for event in replay.saved.events if event.kind == "command.accepted"
                and event.data["action"] == "claim" and event.data["parameters"]["order"] == delivered["data"]["order"]]
    with without_construction(replay, destination, "ridge") as session:
        game = session.game
        receipt = game.state.receipts[game.key("stone", attempt)]
        assert receipt.status == "rejected" and receipt.reason == "no_route_within_deadline"
        wagon = game.state.squads[STONE_WAGON]
        assert wagon.node == "F" and wagon.cargo == {"grain": 2}
        assert game.state.projects["ridge"].state == "approved" and not game.navigation.physical("R-C")
        return {"attempt": receipt.model_dump(), "retained": wagon.cargo, "second": game.state.second,
                "replay": Replay.read(destination).verify()}


def passing_bay_evidence(session: Session, opening: Replay) -> dict:
    game = session.game
    prior = opening.saved.projects["ridge"]
    ridge, bay = game.state.projects["ridge"], game.state.projects["passing_bay"]
    assert ridge == prior and bay.state == "adopted"
    issue_event, built, adoption = (game.event(receipt) for receipt in
                                    (bay.issue_receipt, bay.built_receipt, bay.adopted_receipt))
    sources = [game.event(receipt) for receipt in issue_event.data["evidence"]]
    assert len({event.data["order"] for event in sources}) == 2
    assert {event.data["unit"] for event in sources} == {STONE_WAGON, LANTERN_WAGON}
    assert all(event.data["edge"] == "R-C" and event.data["reason"] == "busy" and event.data["wait"] >= 120
               and event.second > opening.saved.second for event in sources)
    assert built.season == 2 and built.data["investors"] == {"stone": 1, "lantern": 1}
    passage, = [game.event(receipt) for receipt in adoption.data["passages"]]
    assert passage.data["edge"] == "R-C" and passage.data["crossing_with"] and adoption.season == 2
    assert passage.data["unit"] in {STONE_WAGON, LANTERN_WAGON}
    assert any(at >= built.second for at in passage.data["crossing_from"].values())
    delivery = game.event(adoption.data["delivery"])
    assert delivery.data["order"] == passage.data["order"] and delivery.data["grain"] == 2
    assert not game.navigation.shared("R-C")
    return {"restored_at": opening.saved.second, "prior_adoption": prior.adopted_receipt,
            "issue": issue_event.model_dump(), "pressure": [event.model_dump() for event in sources],
            "opening": built.model_dump(), "crossing": passage.model_dump(), "delivery": delivery.model_dump(),
            "adoption": adoption.model_dump()}


def without_passing_bay(replay: Replay, destination: Path, evidence: dict) -> dict:
    crossing = evidence["crossing"]
    unit = next(iter(crossing["data"]["crossing_from"]))
    opened = evidence["opening"]["second"]

    def return_leg(events):
        return next(event for event in events if event.kind == "road.passed" and event.second > opened
                    and event.data["unit"] == unit and event.data["edge"] == "R-C" and event.data["from"] == "C")

    actual_return = return_leg(replay.saved.events)
    with without_construction(replay, destination, "passing_bay") as session:
        game = session.game
        session.set_clock(False)
        at(session, max(replay.saved.second, actual_return.second + session.scenario.edges["R-C"].seconds))
        later = return_leg(game.state.events)
        assert game.state.projects["passing_bay"].state == "approved" and game.navigation.shared("R-C")
        assert not later.data["crossing_with"] and later.second > actual_return.second
        assert game.state.orders[evidence["delivery"]["data"]["order"]].state == "delivered"
        return {"unit": unit, "with_passing_bay": actual_return.second, "without_passing_bay": later.second,
                "return_seconds_saved": later.second - actual_return.second,
                "replay": Replay.read(destination).verify()}
