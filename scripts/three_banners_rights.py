"""Set up and audit the desktop contracts using ordinary Platform commands."""

from __future__ import annotations

from contextlib import closing
from functools import partial
from pathlib import Path

from sim2.bridge.rts.competition import Competition
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session

from three_banners_recovery import order

MABANG = "mabang"
STONE = "stone"
LANTERN = "lantern"
MABANG_WAGON = "mabang:wagon:1"
LANTERN_WAGON = "lantern:wagon:1"
EDGE = "F-C"
RIVER_ROUTE = ["M-F", EDGE]
LATE_OPENING = 1970
DEPARTURE_LOST = 2025
FIRST_EXPIRY = 2145
issue = partial(order, prefix="rights")


def at(session: Session, second: int) -> None:
    assert session.advance(second - session.clock()["world_second"]) == second


def stage_contest(session: Session) -> None:
    session.set_clock(False)
    issue(session, MABANG, "guard", "mabang:guard:1", target="F")
    for faction in (MABANG, LANTERN):
        issue(session, faction, "haul", faction + ":worker:1", target="F", resource="wood", amount=1)
    issue(session, LANTERN, "move", LANTERN_WAGON, target="F")
    at(session, 300)
    issue(session, STONE, "guard", "stone:guard:1", target="F")
    at(session, 310)
    issue(session, MABANG, "haul", "mabang:worker:1", source="M", target="F",
          resource="grain", amount=1, recipient="mabang:guard:1")
    at(session, 500)
    issue(session, MABANG, "set_gate", EDGE, mode="restricted")
    issue(session, LANTERN, "offer_permit", EDGE, partner=MABANG)
    at(session, 501)
    issue(session, MABANG, "accept_permit", "permit:1")
    issue(session, LANTERN, "move", LANTERN_WAGON, target="C", route=[EDGE])
    at(session, 560)
    session.set_clock(True)
    view = session.view(LANTERN)
    assert view["permits"]["permit:1"]["status"] == "suspended"
    assert view["units"][LANTERN_WAGON]["leg"]["entered"] == 502


def stage_renewal(session: Session) -> None:
    session.set_clock(False)
    issue(session, MABANG, "claim", MABANG_WAGON, order="order:1", route=RIVER_ROUTE, return_node="M")
    at(session, 615)
    issue(session, MABANG, "claim", MABANG_WAGON, order="order:2", route=RIVER_ROUTE, return_node="M")
    at(session, 1339)
    issue(session, MABANG, "unload", MABANG_WAGON, resource="grain", amount=2)
    at(session, 1400)
    issue(session, MABANG, "haul", MABANG_WAGON, source="M", target="F", resource="wood", amount=2)
    issue(session, STONE, "haul", "stone:wagon:1", source="S", target="F", resource="wood", amount=2)
    at(session, 1598)
    issue(session, STONE, "guard", "stone:guard:1", target="F")
    at(session, 1770)
    issue(session, MABANG, "move", MABANG_WAGON, target="M")
    at(session, 1891)
    issue(session, MABANG, "load", MABANG_WAGON, resource="grain", amount=2)
    at(session, 1960)
    issue(session, MABANG, "offer_permit", EDGE, partner=STONE, duration=183)
    at(session, 1961)
    issue(session, STONE, "accept_permit", "permit:1")
    issue(session, STONE, "set_gate", EDGE, mode="closed")
    at(session, LATE_OPENING)
    session.set_clock(True)
    view = session.view(MABANG)
    assert view["orders"]["order:1"]["delivered"] == 301 and view["orders"]["order:2"]["delivered"] == 916
    assert view["units"][MABANG_WAGON]["cargo"] == {"grain": 2}
    assert view["permits"]["permit:1"]["starts"] + view["permits"]["permit:1"]["duration"] == FIRST_EXPIRY


def stage_licensed_freight(session: Session) -> None:
    session.set_clock(False)
    issue(session, MABANG, "guard", "mabang:guard:1", target="F")
    for faction in (MABANG, LANTERN):
        issue(session, faction, "haul", faction + ":worker:1", target="F", resource="wood", amount=1)
    issue(session, LANTERN, "load", LANTERN_WAGON, amount=2)
    issue(session, LANTERN, "invest", "beacon", wood=1)
    issue(session, STONE, "haul", "stone:worker:1", target="T", source="W",
          amount=1, project="beacon", build_after_funding=True)
    at(session, 62)
    issue(session, LANTERN, "move", LANTERN_WAGON, target="F")
    at(session, 550)
    issue(session, MABANG, "set_gate", EDGE, mode="restricted")
    issue(session, MABANG, "offer_permit", EDGE, partner=LANTERN, units=[LANTERN_WAGON], direction_from="F")
    at(session, 551)
    session.set_clock(True)
    assert session.view(LANTERN)["edges"]["T-C"]["open"]
    assert session.view(LANTERN)["units"][LANTERN_WAGON]["cargo"] == {"grain": 2}


def licensed_freight_evidence(session: Session) -> dict:
    right = session.road_right(LANTERN, "permit:1", LANTERN_WAGON)
    paid = session.game.event(right["receipts"]["paid"])
    outbound = session.game.event(paid.data["passage"])
    order = session.game.state.orders["order:1"]
    returning, = (event for event in session.game.state.events if event.kind == "road.passed"
                  and event.data["unit"] == LANTERN_WAGON and event.data["from"] == "C")
    assert order.state == "delivered" and outbound.data["order"] == order.id and outbound.data["edge"] == EDGE
    assert returning.data["edge"] == "T-C" and not returning.data["permit"]
    assert session.game.economy.stock(LANTERN, "L", "wood") == session.scenario.factions[LANTERN].stock["L"]["wood"]
    return {"signature": right["receipts"]["signed"], "paid": paid.id, "passage": outbound.id,
            "delivery": order.receipt, "delivered_at": order.delivered, "return": returning.id}


class RightsOpponents(Competition):
    rules_interval = 6

    def __init__(self, session: Session, *, contest: bool):
        super().__init__(session)
        self.contest = contest

    def _run_rules(self, second: int) -> None:
        if self.last_rules == second:
            return
        self.last_rules = second
        if self.contest and second == 750:
            issue(self.session, STONE, "move", "stone:guard:1", target="W")
        if not self.contest:
            for permit in self.session.view(STONE)["permits"].values():
                if permit["state"] == "offered" and permit["proposed_by"] == MABANG:
                    issue(self.session, STONE, "accept_permit", permit["id"])


def contest_evidence(session: Session) -> dict:
    events = session.game.state.events
    right = session.road_right(LANTERN, "permit:1")
    receipts = right["receipts"]
    waiting = next(event for event in events if event.kind == "road.waiting"
                   and event.data["unit"] == LANTERN_WAGON and event.data["reason"] == "gate_contested")
    crossings = [event for event in events if event.kind == "road.passed" and event.data["permit"] == "permit:1"]
    outward, returning = crossings
    assert receipts["contested"] < outward.id < waiting.id < receipts["cleared"] < returning.id
    assert returning.data["from"] == "C" and session.game.event(receipts["cleared"]).second == returning.data["entered"]
    payment, = [event for event in events if event.kind == "agreement.paid"]
    assert payment.data["passage"] == outward.id and payment.id == receipts["paid"]
    assert "breached" not in receipts and session.view(LANTERN)["permits"]["permit:1"]["deposit_locked"] == 1
    return {**receipts, "waiting": waiting.id, "outbound": outward.id, "return": returning.id,
            "outbound_seconds": [outward.data["entered"], outward.second],
            "return_seconds": [returning.data["entered"], returning.second]}


def renewal_evidence(session: Session) -> dict:
    events = session.game.state.events
    book = session.view(MABANG)["books"][0]
    assert book["winner"] == MABANG and book["standings"][MABANG]["delivered"] == 2
    second = session.road_right(MABANG, "permit:2")
    passed = session.game.event(second["first_passage"]["receipt"])
    signed = session.game.event(second["receipts"]["signed"])
    expired = session.game.event(second["receipts"]["expired"])
    paid = session.game.event(second["receipts"]["paid"])
    delivered, = [event for event in events if event.kind == "order.delivered" and event.season == 2]
    assert signed.data["starts"] == FIRST_EXPIRY and signed.second < DEPARTURE_LOST
    assert passed.data["entered"] < expired.second < passed.second == paid.second < delivered.second
    assert passed.data["order"] == delivered.data["order"] and delivered.data["faction"] == MABANG
    return {"winner": book["winner"], "orders": book["standings"][MABANG]["orders"],
            "renewal": signed.id, "new_season_delivery": delivered.id, "new_season_second": delivered.second,
            "new_season_passage": passed.id, "paid": paid.id, "renewal_expired": expired.id}


def fork_before_renewal(replay: Replay, target: Path) -> int:
    renewal_input = next(entry for entry in replay.inputs if entry.action == "commands"
                         and entry.arguments["faction"] == MABANG
                         and any(command["action"] == "offer_permit" and command["parameters"].get("starts")
                                 for command in entry.arguments["commands"]))
    replay.fork(renewal_input.second, target, after_input=renewal_input.sequence - 1)
    return renewal_input.second


def without_renewal(replay: Replay, target: Path) -> dict:
    fork_before_renewal(replay, target)
    with closing(Session(replay.scenario, target)) as session:
        session.set_clock(False)
        at(session, DEPARTURE_LOST - 1)
        order_before = session.view(MABANG)["orders"]["order:1"]
        assert order_before["open_since"] == 301
        at(session, DEPARTURE_LOST)
        order_after = session.view(MABANG)["orders"]["order:1"]
        assert order_after["open_since"] is None
        at(session, FIRST_EXPIRY)
        detail = session.road_right(MABANG, "permit:1", MABANG_WAGON)
        assert detail["status"] == "expired" and not detail["season_routes"][0]["can_depart"]
        at(session, session.scenario.season_seconds)
        book = session.view(MABANG)["books"][0]
        assert book["winner"] == "" and book["standings"][MABANG]["delivered"] == 2
        assert book["standings"][MABANG]["reason"] == "continuously_operating_route"
    return {"delivery_count": 2, "route_lost_at": DEPARTURE_LOST, "permit_expired_at": FIRST_EXPIRY,
            "expiry_receipt": detail["receipts"]["expired"], "winner": book["winner"],
            "replay": Replay.read(target).verify()}


def with_renewal_gap(replay: Replay, target: Path) -> dict:
    start = fork_before_renewal(replay, target)
    gap_ends = FIRST_EXPIRY + 5
    with closing(Session(replay.scenario, target)) as session:
        session.set_clock(False)
        issue(session, MABANG, "offer_permit", EDGE, partner=STONE, starts=gap_ends, duration=183)
        at(session, start + 1)
        issue(session, STONE, "accept_permit", "permit:2")
        at(session, start + 2)
        quote, = session.road_right(MABANG, "permit:2")["season_routes"]
        assert quote["can_depart"] and not quote["continues_through_review"]
        assert quote["projected_interruption"] == FIRST_EXPIRY
        at(session, session.scenario.season_seconds)
        view = session.view(MABANG)
        assert view["orders"]["order:1"]["open_since"] == gap_ends
        book = view["books"][0]
        assert book["winner"] == "" and book["standings"][MABANG]["delivered"] == 2
    return {"starts": gap_ends, "interrupted_at": FIRST_EXPIRY, "resumed_at": gap_ends,
            "can_depart_at_season_end": quote["can_depart"], "winner": book["winner"],
            "replay": Replay.read(target).verify()}
