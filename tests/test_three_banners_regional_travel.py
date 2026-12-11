from contextlib import closing

import pytest

from sim2.bridge.rts.competition import Competition
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command
from sim2.world.rts.scenario import Scenario
from worlds import world_path


@pytest.mark.parametrize(("world", "side", "delay", "escort", "entrance"), [
    ("three_banners_reed_delta", "lantern", 0, False, "L-C"),
    ("three_banners_reed_delta", "lantern", 205, False, "F-C"),
    ("three_banners_red_pass", "stone", 0, False, "F-C"),
    ("three_banners_red_pass", "stone", 0, True, "S-C"),
])
def test_regional_choice_changes_actual_delivery(tmp_path, world, side, delay, escort, entrance):
    scenario = Scenario.from_package(world_path(world), scoring="valley")
    save = tmp_path / "regional.sqlite"
    with closing(Session(scenario, save)) as session:
        session.set_clock(False)
        def send(unit, action, **parameters):
            view = session.view(side)
            session.submit(side, "rules", Command(command_id=action, controller_epoch=view["control"][side]["epoch"],
                action=action, object_id=unit, parameters=parameters, if_version=view["units"][unit]["version"]))
        wagon, guard = side + ":wagon:1", side + ":guard:1"
        if escort:
            send(guard, "escort", wagon=wagon)
            session.advance(1)
        session.advance(delay)
        quote = session.forecast(side, wagon, "C", delivery=True, order_id="order:1")
        assert quote["route"][-1] == entrance
        send(wagon, "claim", order="order:1", route=quote["route"])
        session.advance(quote["finish"] - session.clock()["world_second"])
        event, = [e for e in session.game.state.events if e.kind == "order.delivered"]
        assert (event.second, event.data["entrance"]) == (quote["finish"], entrance)
        if escort:
            assert session.game.state.squads[guard].node == "C"
        if entrance == "L-C":
            entry, = [e for e in session.game.state.events if e.kind == "road.entered"
                      and e.data["unit"] == wagon and e.data["from"] == "L" and e.data["to"] == "C"]
            assert entry.second == scenario.edges[entrance].boarding.offset
    assert Replay.read(save).verify()["verified"]


def test_tidal_lane_forecast_accounts_for_missed_windows_in_the_queue():
    scenario = Scenario.from_package(world_path("three_banners_reed_delta"), scoring="valley")
    with closing(Session(scenario, None)) as session:
        session.set_clock(False)
        session.advance(150)
        game, edge = session.game, "L-C"
        for unit_id in ("lantern:worker:1", "lantern:guard:1"):
            unit = game.state.squads[unit_id]
            unit.queued_edge, unit.queued_since = edge, 150
        wagon = game.state.squads["lantern:wagon:1"]
        # Both crews rank ahead of an arrival at 151. The first enters at 150,
        # the second at 750. This wagon must wait for the opening at 1350.
        free = game.navigation.lane_time(wagon, edge, "L", 151)
        assert free == 855
        assert game.navigation.planned_entry(wagon, edge, "L", free, False) == 1350


def test_rules_use_a_convoy_when_only_the_escorted_route_can_deliver(tmp_path):
    normal = Scenario.from_package(world_path("three_banners_red_pass"), scoring="freight")
    factions = {**normal.factions, "stone": normal.factions["stone"].model_copy(update={"policy": "trade"})}
    scenario = normal.model_copy(update={"factions": factions, "market": normal.market.model_copy(
        update={"order_seconds": 400})})
    save = tmp_path / "convoy.sqlite"
    with closing(Session(scenario, save)) as session:
        view = session.view("stone")
        offer = view["convoy_quotes"][0]
        assert offer["finish"] == 281 < offer["deadline"] < offer["ordinary_finish"] == 571
        assert not session.view(observer=True).get("convoy_quotes")
        assert all(row["guard"].startswith("mabang:") for row in session.view("mabang").get("convoy_quotes", []))
        session.set_clock(False)
        Competition(session).advance(575)
        deliveries = [e.data for e in session.game.state.events if e.kind == "order.delivered"]
        assert any(row["faction"] == "stone" and row["entrance"] == "S-C" for row in deliveries)
        convoys = [e.data for e in session.game.state.events if e.kind == "road.entered" and e.data["edge"] == "S-C"
                   and e.data["from"] == "S"]
        assert convoys and all(row["group"] == [row["faction"] + ":guard:1"] for row in convoys)
    assert Replay.read(save).verify()["verified"]


@pytest.mark.parametrize(("change", "reason"), [
    ({"order": "not-an-open-order"}, "order_not_open"),
    ({"escort_version": 0}, "stale_unit_version"),
])
def test_failed_convoy_claim_does_not_take_over_the_guard(change, reason):
    scenario = Scenario.from_package(world_path("three_banners_red_pass"), scoring="valley")
    with closing(Session(scenario, None)) as session:
        side = "stone"
        view = session.view(side)
        offer = view["convoy_quotes"][0]
        draft = offer["draft"]
        params = {**draft["parameters"], **change}
        order = Command(command_id="invalid-convoy", controller_epoch=view["control"][side]["epoch"],
                        **{**draft, "parameters": params})
        session.submit(side, "rules", order)
        session.set_clock(False)
        session.advance(1)
        receipt = session.game.state.receipts[side + "/invalid-convoy"]
        assert receipt.status == "rejected" and receipt.reason == reason
        after = session.view(side)
        guard = after["units"][offer["guard"]]
        assert guard["escort"] == "" and guard["version"] == draft["parameters"]["escort_version"]
        assert after["stocks"]["S"]["grain"] == view["stocks"]["S"]["grain"]
        assert after["orders"][offer["order"]]["state"] == "open"
        session.submit(side, "rules", Command(command_id="convoy", controller_epoch=view["control"][side]["epoch"],
                                              **draft))
        session.advance(offer["finish"])
        assert session.game.state.receipts[side + "/convoy"].status == "accepted"
        delivered, = [e for e in session.game.state.events if e.kind == "order.delivered"]
        assert (delivered.second, delivered.data["entrance"]) == (offer["finish"] + 1, "S-C")
