"""Seasonal logistics and the distinction between a shared title and a solo win."""

from contextlib import closing
from copy import deepcopy

import pytest

from scripts.check_three_banners_civic_campaign import at, order
from scripts.check_three_banners_endurance import edition_report
from scripts.check_three_banners_innovation import compare_trip
from sim2.bridge.rts.strategy import MANDATE_SECONDS, preserve_signature, protect_mandate, recheck
from sim2.bridge.rts.valley import ValleyOrders, valley_goal
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command
from sim2.world.rts.scenario import Scenario
from worlds import world_path


def scenario(world="three_banners_red_pass"):
    return Scenario.from_package(world_path(world), scoring="valley")


def test_one_shot_dispatch_survives_reload_and_releases_without_a_claim(tmp_path):
    db = tmp_path / "waiting.sqlite"
    with closing(Session(scenario(), db)) as session:
        session.set_clock(False)
        order(session, "stone", "dispatch", "stone:wagon:1", wait_until=60, min_grain=99)
        at(session, 60)
        assert session.view("stone")["units"]["stone:wagon:1"]["dispatch"]["wait_until"] == 60
    with closing(Session(scenario(), db)) as session:
        session.set_clock(False)
        at(session, 62)
        assert not session.view("stone")["units"]["stone:wagon:1"]["dispatch"]
        assert sum(e.kind == "dispatch.released" for e in session.game.state.events) == 1
    assert Replay.read(db).verify()["verified"]


def test_one_shot_dispatch_keeps_delivery_after_window_and_never_repeats(tmp_path):
    db = tmp_path / "one.sqlite"
    with closing(Session(scenario(), db)) as session:
        session.set_clock(False)
        order(session, "stone", "escort", "stone:guard:1", wagon="stone:wagon:1")
        order(session, "stone", "dispatch", "stone:wagon:1", wait_until=12, min_grain=2, max_fee=0)
        at(session, 13)
        wagon = session.view("stone")["units"]["stone:wagon:1"]
        assert wagon["order_id"] and not wagon["dispatch"]
        at(session, 1500)
        events = session.game.state.events
        assert sum(e.kind == "order.claimed" for e in events) == 1
        delivery, = [e for e in events if e.kind == "order.delivered"]
        assert delivery.data["entrance"] == "S-C"
        receipt, = [e.id for e in events if e.kind == "command.accepted" and e.data["action"] == "dispatch"]
        session.game.materials.validate()
    assert Replay.read(db).verify()["verified"]
    branches = compare_trip(db, receipt)
    assert branches["with_trip"]["delivered"]["stone"] == 1
    assert branches["without_trip"]["delivered"]["stone"] == 0


@pytest.mark.parametrize("params", [{"wait_until": 0}, {"wait_until": 2160},
                                    {"wait_until": 10, "preload": True}])
def test_wait_window_rejection_rolls_back(params):
    with closing(Session(scenario(), None)) as session:
        session.set_clock(False)
        unit = "stone:wagon:1"
        before = session.view("stone")["units"][unit]
        command = Command(command_id="window", object_id=unit, action="dispatch", parameters=params,
                          if_version=before["version"], controller_epoch=session.game.state.control["stone"].epoch)
        session.submit("stone", session.game.state.control["stone"].kind, command)
        session.advance(1)
        rejected, = [e for e in session.game.state.events if e.kind == "command.rejected"]
        assert rejected.data["reason"] == "invalid_dispatch_window"
        after = session.view("stone")["units"][unit]
        assert not after["dispatch"] and after["version"] == before["version"]


def works_view():
    with closing(Session(scenario(), None)) as session:
        v = session.view("stone")
    valley = v["valley"]
    valley["season_in_edition"] = v["campaign_seasons"]
    for row in valley["standings"].values():
        row.update(seasons=2, honors=2, needed=0)
    road = next(f for f in valley["works"]["facilities"] if f["edge"] == "T-C")
    road.update(steward="stone", eligible=True, open=True, version=3, worn=True)
    valley["compacts"]["records"] = {
        guest: dict(state="signed", edge="T-C", signature=3, guest=guest, sponsor="stone")
        for guest in ("lantern", "mabang")}
    return v, road


def test_protect_renewed_road_until_guests_can_answer_then_allow_idle_repair():
    view, road = works_view()
    repair = Command(command_id="r", object_id="stone:worker:1", action="maintain",
                     controller_epoch=1, parameters={"edge": "T-C"})
    screened = []
    assert protect_mandate([repair], view, "works", screened) == []
    assert screened[0]["reason"] == "keep_active_signature"
    view["valley"]["compacts"]["records"]["mabang"]["signature"] = 2
    assert not preserve_signature(view, road)
    view["books"] = [{"works_result": {"versions": [
        dict(edge="T-C", version=3, steward="stone", beneficiaries={"lantern": 1, "mabang": 1})]}}]
    view["world_second"] = view["season_began"] + 2 * MANDATE_SECONDS - 1
    assert preserve_signature(view, road)
    view["world_second"] += 1
    assert protect_mandate([repair], view, "works", []) == [repair]
    road["beneficiaries"]["mabang"] = 1
    assert preserve_signature(view, road)


def test_second_sale_leaves_a_market_order_for_the_missing_guest():
    view, road = works_view()
    tactics = ValleyOrders(view)
    assert tactics.trade_window()
    tactics.compete_for_trade(tactics.trade_window())
    assert tactics.result["stone:guard:1"]["action"] == "escort"
    assert tactics.result["stone:wagon:1"]["parameters"]["wait_until"] == MANDATE_SECONDS
    view["orders"] = {"own": dict(state="delivered", season=view["season"], faction="stone")}
    road["beneficiaries"]["mabang"] = 1
    assert not tactics.trade_window()
    view["orders"]["other"] = dict(state="claimed", season=view["season"], faction="lantern")
    assert tactics.trade_window()
    assert len(road["beneficiaries"]) == 1
    view["orders"]["other"]["state"] = "expired"
    assert not tactics.trade_window()
    road["beneficiaries"]["lantern"] = 1
    assert tactics.trade_window()


def test_established_supply_line_survives_a_tighter_home_march_budget():
    with closing(Session(scenario("three_banners_tea_pass"), None)) as session:
        view = session.view("lantern")
    plan = view["valley"]["post_plan"]
    plan["max_home_march_seconds"] = 100
    assert valley_goal(view) == "commerce"
    guard = view["units"]["lantern:guard:1"]
    guard.update(stance="guard", node=view["valley"]["main_post"])
    view["units"]["lantern:guard:2"] = dict(guard, node=plan["secondary"], id="lantern:guard:2")
    assert valley_goal(view) == "commerce"
    view["units"]["lantern:wagon:1"]["job"] = {
        "details": {"recipient": guard["id"], "repeat": True}}
    assert valley_goal(view) == "defense"


def test_sole_works_report_never_conflates_trade_assisted_and_zero_delivery_wins():
    book = {"season": 1, "honors": {"works": "stone"}, "campaign": ["stone"],
            "standings": {s: {"delivered": 0} for s in ("mabang", "stone", "lantern")},
            "works_result": {"versions": [dict(steward="stone", edge="T-C", version=1,
                                               beneficiaries={"mabang": 1, "lantern": 1})]}}
    books = [dict(deepcopy(book), season=i) for i in (1, 2, 3)]
    assert edition_report(books)["zero_delivery_works_champion"] == "stone"
    books[0]["standings"]["stone"]["delivered"] = 1
    assert edition_report(books)["sole_works_champion"] == "stone"
    assert not edition_report(books)["zero_delivery_works_champion"]
    books[2]["campaign"] = ["stone", "lantern"]
    assert not edition_report(books)["sole_works_champion"]


def test_an_inspection_with_two_waiting_guests_precedes_an_empty_road():
    view, signed = works_view()
    signed.update(eligible=False, worn=False)
    idle = next(f for f in view["valley"]["works"]["facilities"] if f["edge"] == "F-C")
    idle.update(steward="stone", open=True, eligible=False, worn=False)
    tactics = ValleyOrders({**view, "strategic_path": "works"})
    tactics.build_and_maintain()
    draft = tactics.result["stone:worker:1"]
    assert draft["action"] == "inspect" and draft["parameters"] == {"edge": "T-C"}


def test_new_plan_drops_a_repeat_inspection_but_can_inspect_after_rollover():
    view, road = works_view()
    inspect = Command(command_id="visit", object_id="stone:worker:1", action="inspect",
                      controller_epoch=1, parameters={"edge": road["edge"]})
    screened = []
    assert not recheck([inspect], view, screened)
    assert screened[0]["reason"] == "already_inspected"
    road["eligible"] = False
    assert recheck([inspect], view, []) == [inspect]


def test_early_recovery_needs_a_separate_route_and_enough_seasons():
    view, signed = works_view()
    valley = view["valley"]
    valley["season_in_edition"] = 2
    valley["standings"]["stone"].update(seasons=0, needed=2)
    assert ValleyOrders(view).trade_window()
    valley["season_in_edition"] = 3
    assert not ValleyOrders(view).trade_window()
    valley["season_in_edition"] = 2
    view["edges"]["S-C"]["open"] = False
    assert not ValleyOrders(view).trade_window()
    view["edges"]["S-C"]["open"] = True
    valley["standings"]["stone"].update(seasons=1, needed=1)
    assert not ValleyOrders(view).trade_window()
    signed["beneficiaries"]["mabang"] = 1
    assert ValleyOrders(view).trade_window()


def test_previous_customers_allow_one_outing_but_never_count_as_this_seasons_users():
    view, road = works_view()
    view["valley"]["compacts"]["records"].clear()
    view["books"] = [{"works_result": {"versions": [
        dict(edge="T-C", version=3, steward="stone", beneficiaries={"lantern": 1, "mabang": 1})]}}]
    assert ValleyOrders(view).trade_window()
    view["orders"] = {"own": dict(state="delivered", season=view["season"], faction="stone")}
    assert not ValleyOrders(view).trade_window()
    view["orders"].clear()
    road["version"] += 1
    assert not ValleyOrders(view).trade_window()


def test_trailing_commander_can_bid_early_but_leaves_the_last_two_reviews_to_the_guest():
    view, road = works_view()
    view["strategic_path"] = "works"
    view["orders"] = {"own": dict(state="delivered", season=view["season"], faction="stone")}
    view["valley"]["standings"]["stone"].update(seasons=1, needed=1)
    view["world_second"] = view["season_end"] - 2 * MANDATE_SECONDS - 30
    assert ValleyOrders(view).trade_window() is None
    road["beneficiaries"]["mabang"] = 1
    deadline = view["season_end"] - 2 * MANDATE_SECONDS - 1
    assert ValleyOrders(view).trade_window() == deadline
    view["world_second"] = deadline
    assert ValleyOrders(view).trade_window() is None
    view["orders"]["guest"] = dict(state="claimed", season=view["season"], faction="lantern")
    assert ValleyOrders(view).trade_window() == deadline + MANDATE_SECONDS


def test_finished_work_recovers_surplus_timber_before_competing_for_freight():
    view, _ = works_view()
    wagon = view["units"]["stone:wagon:1"]
    wagon.update(node="T", cargo={"wood": 1})
    tactics = ValleyOrders(view)
    tactics.compete_for_trade(tactics.trade_window())
    assert tactics.result[wagon["id"]]["parameters"] == {"target": "S"}
    view["world_second"] = view["season_end"] - 240
    reposition = ValleyOrders(view)
    reposition.prepare_inspection()
    assert reposition.result[wagon["id"]]["action"] == "move"
    wagon["node"] = "S"
    returning = ValleyOrders(view)
    returning.build_and_maintain(keep_grain=True)
    assert returning.result[wagon["id"]]["action"] == "unload"
    wagon["node"] = "T"
    wagon["held_since"] = 0
    held = ValleyOrders(view)
    held.prepare_inspection()
    assert wagon["id"] not in held.result
