from contextlib import closing

import pytest

from scripts.check_three_banners_tea_fair import FACTION, order
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command
from sim2.world.rts.scenario import Scenario
from worlds import world_path


@pytest.fixture
def schedule():
    return {"closing_rates": [{"inputs": ["bamboo"], "per_unit": 5, "output": "wood"}], "bids": {
        "weave": {"name": "编篓", "seconds": 3, "gain": {"bamboo": 5}},
        "mill": {"name": "修木", "seconds": 4, "cost": {"bamboo": 2}, "gain": {"wood": 1}},
        "cash": {"name": "售出", "seconds": 2, "gain": {"scrip": 5}},
    }, "lots": [
        {"name": "竹排", "at": 0, "window": 5, "bids": ["weave", "mill"]},
        {"name": "木行", "at": 3, "window": 4, "bids": ["mill", "cash"]},
    ]}


def test_consumed_once_and_rejections_preserve_balance_across_resume(tmp_path, schedule):
    scenario = Scenario.from_package(world_path("three_banners_tea_pass"), scoring="valley")
    save = tmp_path / "fair.sqlite"
    with closing(Session(scenario, save)) as session:
        session.set_controller(FACTION, "player")
        session.open_fair(FACTION, schedule)
        view = session.view(FACTION)["fair"]
        assert view["lots"][0]["arrival"] and view["next"]["at"] == 3
        assert not view["lots"][0]["bids"]["mill"]["available"] and "fair" not in session.view("stone")
        bad = order(session, "lot-1", "take_consignment", bid="mill")
        epoch = session.view(FACTION)["control"][FACTION]["epoch"]
        first = Command(command_id="first", controller_epoch=epoch, action="take_consignment",
                        object_id="lot-1", parameters={"bid": "weave"})
        session.submit(FACTION, "player", first)
        session.submit(FACTION, "player", first)
        session.submit(FACTION, "player", first.model_copy(update={"command_id": "duplicate"}))
        session.advance(2)
        assert session.view(FACTION)["world_second"] == 0
        session.set_clock(False)
        session.advance(1)
        assert session.game.state.receipts[f"{FACTION}/{bad}"].reason == "insufficient_bid_stock"
        assert session.game.state.receipts[f"{FACTION}/duplicate"].reason == "consignment_closed"
        assert session.view(FACTION)["fair"]["working"][0]["due"] == 4
    with closing(Session(scenario, save)) as session:
        session.advance(3)
        view = session.view(FACTION)["fair"]
        assert view["balance"]["bamboo"] == 5 and view["recent"]["receipt"]
        initial = view["balance"]["wood"]
        order(session, "lot-2", "take_consignment", bid="mill")
        session.advance(3)
        view = session.view(FACTION)["fair"]
        assert view["balance"]["bamboo"] == 3 and view["working"] and not view["closed"]
        session.advance(8)
        view = session.view(FACTION)["fair"]
        assert view["closed"] and view["balance"]["wood"] == initial + 1
        assert [e.kind for e in session.game.state.events].count("fair.settled") == 2
    assert Replay.read(save).verify()["verified"]


def test_last_tick_expires_and_remaining_bundles_exchange_once(schedule):
    scenario = Scenario.from_package(world_path("three_banners_tea_pass"), scoring="valley")
    with closing(Session(scenario, None)) as session:
        session.set_controller(FACTION, "player")
        session.open_fair(FACTION, schedule)
        session.set_clock(False)
        before = session.view(FACTION)["fair"]["balance"]
        order(session, "lot-1", "take_consignment", bid="weave")
        session.advance(6)
        assert not session.view(FACTION)["fair"]["lots"]
        late = order(session, "lot-2", "take_consignment", bid="cash")
        session.advance(20)
        view = session.view(FACTION)["fair"]
        assert session.game.state.receipts[f"{FACTION}/{late}"].reason == "consignment_closed"
        assert view["balance"]["wood"] == before["wood"] + 1 and view["balance"]["bamboo"] == 0
        assert sum(e.kind == "fair.closed" for e in session.game.state.events) == 1
        session.game.materials.validate()


def test_simultaneous_batches_settle_in_the_same_order_after_restart(tmp_path, schedule):
    scenario = Scenario.from_package(world_path("three_banners_tea_pass"), scoring="valley")
    save = tmp_path / "coincident.sqlite"
    schedule["lots"][0]["window"] = 10
    schedule["lots"][0]["bids"].append("cash")
    with closing(Session(scenario, save)) as session:
        session.set_controller(FACTION, "player")
        session.open_fair(FACTION, schedule)
        session.set_clock(False)
        session.advance(3)
        order(session, "lot-2", "take_consignment", bid="cash")
        order(session, "lot-1", "take_consignment", bid="cash")
        session.advance(1)
        assert [job.due for job in session.game.state.fair.jobs.values()] == [6, 6]
    with closing(Session(scenario, save)) as session:
        session.advance(2)
        facts = [e.data["lot"] for e in session.game.state.events if e.kind == "fair.settled"]
        assert facts == ["lot-1", "lot-2"]
    assert Replay.read(save).verify()["verified"]


@pytest.mark.parametrize("opening", ["west_relief", "east_detour"])
def test_every_counted_choice_has_three_distinct_verified_outcomes(tmp_path, opening):
    from scripts.check_three_banners_tea_fair import verify_opening

    run = verify_opening(tmp_path / opening, opening)
    assert run["count"] >= 20 and min(run["widths"]) >= 3
    assert run["count"] == 25 and run["categories"] == {
        "fair": 20, "transport": 1, "supply": 1, "defense": 1, "logistics": 1, "works": 1,
    }
    assert run["seconds_at_normal_speed"] == 600 and run["replay"]["verified"]


@pytest.mark.parametrize("world", ["three_banners", "three_banners_reed_delta", "three_banners_red_pass", "three_banners_tea_pass"])
def test_commander_uses_the_same_authorized_choices_on_each_map(tmp_path, schedule, world):
    from concurrent.futures import Future
    from sim2.bridge.rts.models import ModelCommanders, Planning
    from sim2.bridge.rts.rules import RulesCommander

    scenario = Scenario.from_package(world_path(world), scoring="valley")
    save = tmp_path / "commander.sqlite"
    with closing(Session(scenario, save)) as session:
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = session, RulesCommander()
        epoch = session.set_controller(FACTION, "agent")
        assert "take_consignment" not in model._input(session.view(FACTION)).get("command_opportunities", {})
        session.open_fair(FACTION, schedule)
        context = model._input(session.view(FACTION))
        assert "minimum_points" not in context["season_goal"]
        assert "take_consignment" not in model._input(session.view("stone")).get("command_opportunities", {})
        assert "command_opportunities" not in session.view(observer=True)
        offers = context["command_opportunities"]
        assert [row["object_id"] for row in offers["take_consignment"]] == ["lot-1"]
        if scenario.camp_orders:
            crew, = offers["camp_order"]
            assert crew["object_id"] == "mabang:worker:1"
            assert "provision" in {row["draft"]["parameters"]["order"] for row in crew["options"]}
        turn = Planning("commander", FACTION, 0, epoch, 0, context, Future())
        def bid(lot, key):
            return {"action": "take_consignment", "object_id": lot, "parameters": {"bid": key}}
        commands, skipped = model._commands(turn, [bid("lot-2", "cash"), bid("lot-1", "mill"),
                                                    bid("lot-1", "weave"), bid("lot-1", "weave")])
        assert [s["reason"] for s in skipped] == ["unavailable_option", "unavailable_option", "unavailable_or_duplicate_object"]
        assert len(commands) == 1
        assert model._commands(turn, [bid("lot-1", "weave")], settles_at=5)[1][0]["reason"] == "opportunity_expired"
        session.submit_plan(FACTION, 0, epoch, {"goal": "编篓", "alternative": "保留物资", "screened": skipped}, commands)
        session.set_clock(False)
        session.advance(4)
        assert session.view(FACTION)["fair"]["balance"]["bamboo"] == 5
    assert Replay.read(save).verify()["verified"]


def test_short_window_prompts_only_eligible_commander_once(schedule):
    from sim2.bridge.rts.models import ModelCommanders
    from sim2.bridge.rts.rules import RulesCommander

    scenario = Scenario.from_package(world_path("three_banners_red_pass"), scoring="valley")
    with closing(Session(scenario, None)) as session:
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options = session, RulesCommander()
        model.tasks, model.draining, model.last, model.last_epoch, model.last_second = {}, {}, {}, {}, -1
        for side in [FACTION, "stone"]:
            session.set_controller(side, "agent")
        requested = []
        def record(key, role, second, context, *, faction="", epoch=0, cursor=0):
            if role == "commander":
                requested.append((key, second))
            model.last[key], model.last_epoch[key] = (second, cursor), epoch
        model._request = record
        session.set_clock(False)
        model.poll()
        requested.clear()
        session.advance(1)
        session.open_fair(FACTION, schedule)
        model.poll()
        session.advance(1)
        model.poll()
        session.advance(2)
        model.poll()
        assert requested == [(FACTION, 1), (FACTION, 4)]


@pytest.mark.parametrize(("choice", "expected"), [("编篓", "weave"), (None, None), ("修木", None), ("0", None)])
def test_visible_bid_is_scoped_and_an_invalid_bid_preserves_other_orders(schedule, choice, expected):
    from concurrent.futures import Future
    from sim2.agents.session import AgentTurn
    from sim2.bridge.rts.models import ModelCommanders, Planning
    from sim2.bridge.rts.rules import RulesCommander

    scenario = Scenario.from_package(world_path("three_banners"), scoring="valley")
    with closing(Session(scenario, None)) as session:
        model = ModelCommanders.__new__(ModelCommanders)
        model.session, model.options, model.failures = session, RulesCommander(), {}
        epoch = session.set_controller(FACTION, "agent")
        session.open_fair(FACTION, schedule)
        context = model._input(session.view(FACTION))
        future = Future()
        draft = {"action": "guard", "object_id": "mabang:guard:1", "parameters": {"target": "F"}}
        result = {"goal": "看守河渡", "alternative": "争夺时增援", "commands": [draft],
                  "offer_choices": {"lot-1": choice}}
        future.set_result(AgentTurn("commander", "rts.commander", {}, {"status": "accepted", "output": result}, 1))
        model._complete(FACTION, Planning("commander", FACTION, 0, epoch, 0, context, future))
        session.set_clock(False)
        session.advance(1)
        events = session.game.state.events
        assert any(e.kind == "command.accepted" and e.data["action"] == "guard" for e in events)
        assert [e.data["bid"] for e in events if e.kind == "fair.booked"] == ([expected] if expected else [])
        assert bool(session.view(FACTION)["plan"]["screened"]) == (choice in ("修木", "0"))
