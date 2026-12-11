from contextlib import closing

import pytest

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
