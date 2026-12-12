from contextlib import closing

import pytest
from worlds import world_path

from scripts.check_three_banners_tea_fair import check_receipt, order
from scripts.check_three_banners_tea_openings import compare_followup, compare_opening
from scripts.three_banners_playtest import inspect_playtest
from sim2.bridge.rts.openings import create_opening
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.world.rts.scenario import Scenario


@pytest.mark.parametrize(("name", "decision", "second", "entrance", "delivered"), [
    ("west_relief", "guard", 320, "F-C", 716),
    ("east_detour", "reroute", 397, "T-C", 813),
])
def test_tea_pass_decision_changes_the_same_loaded_order(tmp_path, name, decision, second, entrance, delivered):
    package = world_path("three_banners_tea_pass")
    directory = tmp_path / name
    result = compare_opening(directory, name)
    checkpoint = directory / "start.sqlite"
    with pytest.raises(FileExistsError):
        create_opening(package, name, checkpoint, scoring="valley")
    with closing(Session(Scenario.from_package(package, scoring="valley"), checkpoint)) as session:
        v = session.view("mabang")
        assert session.player_faction() == "mabang" and v["paused"] and v["world_second"] == second
        assert v["units"]["mabang:wagon:1"]["blocked_reason"] == "gate_contested"
        assert v["nodes"]["F"]["guard_power"] == {"mabang": 1, "lantern": 1}
        assert v["edges"]["T-C"]["open"] == (name == "east_detour")
        rescue = v["freight_rescue"]["mabang:wagon:1"]
        assert rescue["deadline"] == 871 and rescue["edge"] == "F-C"
        assert rescue["home"] == {"route": ["M-F"], "arrives": second + 96, "fee_wood": 0, "node": "M"}
        assert rescue["relief"] == {"guard": "mabang:guard:2", "arrival": second + 96,
                                     "clears": second + 156, "finish": second + 396}
        assert rescue["detours"] == ({"T-C": {"route": ["W-F", "W-T", "T-C"], "finish": 813,
                                               "fee_wood": 0, "queue_seconds": 0}} if decision == "reroute" else {})
        assert "freight_rescue" not in session.view(observer=True)
        assert "mabang:wagon:1" not in session.view("lantern").get("freight_rescue", {})
    recording = inspect_playtest(Replay.read(checkpoint), "mabang")
    assert recording["first_control"]["second"] == second
    assert recording["player_orders"] == []
    assert result["deadline"] == 871 and result["distinct_results"] == (3 if name == "east_detour" else 2)
    wait, act = result["branches"]["wait"], result["branches"][decision]
    assert wait["result"] == "order.expired" and wait["second"] == 871 and wait["cargo_after"] == {"grain": 2}
    assert (act["result"], act["second"], act["entrance"], act["grain_delivered"]) == (
        "order.delivered", delivered, entrance, 2)
    if decision == "reroute":
        reinforcement = result["branches"]["guard"]
        assert (reinforcement["second"], reinforcement["entrance"], reinforcement["reserve_guard_node"]) == (793, "F-C", "F")
        assert act["reserve_guard_node"] == "M"
        assert act["quote"]["finish"] == 813 and act["quote"]["deadline"] == 871
    assert wait["replay"]["verified"] and act["replay"]["verified"]


@pytest.mark.parametrize(("name", "scoring"), [("east_detour", "freight"), ("missing", "valley")])
def test_invalid_opening_leaves_no_save(tmp_path, name, scoring):
    destination = tmp_path / "new.sqlite"
    with pytest.raises(ValueError, match="unavailable"):
        create_opening(world_path("three_banners_tea_pass"), name, destination, scoring=scoring)
    assert not destination.exists()


def test_detoured_wagon_leaves_crew_free_for_a_second_decision(tmp_path):
    east = tmp_path / "east"
    first = compare_opening(east, "east_detour", active_opponents=True)
    report = compare_followup(east / "reroute.sqlite", tmp_path / "meal", first["start_second"])
    assert (report["takeover_second"], report["choice_second"], report["through_second"]) == (397, 481, 1117)
    choices = report["branches"]
    assert all(row["delivery"]["second"] == 813 and row["meal"]["second"] == 721
               and row["replay"]["verified"] for row in choices.values())
    assert choices["haul"]["meal"]["result"] == "guard.ration" and choices["haul"]["meal"]["supplies"]
    assert choices["collect"]["meal"]["result"] == choices["wait"]["meal"]["result"] == "guard.hungry"
    assert choices["collect"]["home_grain"] > choices["haul"]["home_grain"] > choices["wait"]["home_grain"]


def test_return_from_contest_releases_order_but_keeps_grain(tmp_path):
    package = world_path("three_banners_tea_pass")
    checkpoint = tmp_path / "return.sqlite"
    create_opening(package, "east_detour", checkpoint, scoring="valley")
    with closing(Session(Scenario.from_package(package, scoring="valley"), checkpoint)) as session:
        wagon = "mabang:wagon:1"
        view = session.view("mabang")
        home = view["freight_rescue"][wagon]["home"]
        ticket = order(session, wagon, "move", target=home["node"])
        session.set_clock(False)
        session.advance(home["arrives"] - view["world_second"])
        check_receipt(session, ticket)
        after = session.view("mabang")
        cart = after["units"][wagon]
        assert cart["node"] == home["node"] and not cart["order_id"] and cart["cargo"] == {"grain": 2}
        assert "freight_rescue" not in after


@pytest.mark.parametrize(("delay", "result"), [(58, "order.delivered"), (59, "order.expired")])
def test_detour_compares_the_command_tick_against_the_inclusive_deadline(tmp_path, delay, result):
    package = world_path("three_banners_tea_pass")
    checkpoint = tmp_path / "last_tick.sqlite"
    create_opening(package, "east_detour", checkpoint, scoring="valley")
    with closing(Session(Scenario.from_package(package, scoring="valley"), checkpoint)) as session:
        wagon = "mabang:wagon:1"
        session.set_clock(False)
        session.advance(delay)
        rescue = session.view("mabang")["freight_rescue"][wagon]
        quote = session.forecast("mabang", wagon, "C", delivery=True, entrance="T-C")
        assert rescue["detours"]["T-C"]["finish"] == quote["finish"] == 813 + delay
        assert (quote["finish"] <= rescue["deadline"]) == (result == "order.delivered")
        ticket = order(session, wagon, "reroute", route=quote["route"])
        session.advance(900 - session.game.state.second)
        check_receipt(session, ticket)
        outcome, = [event for event in session.game.state.events if event.data.get("order") == "order:1"
                    and event.kind in {"order.delivered", "order.expired"}]
        assert (outcome.kind, outcome.second) == (result, rescue["deadline"])
