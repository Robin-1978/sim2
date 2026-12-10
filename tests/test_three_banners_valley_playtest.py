from contextlib import closing
from pathlib import Path

from scripts.three_banners_playtest import inspect_playtest
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import Command
from sim2.world.rts.scenario import Scenario


def test_playtest_matches_replacement_to_affected_route_and_keeps_the_settlement_after_handoff(tmp_path):
    package = Path(__file__).resolve().parents[1] / "worlds" / "three_banners"
    scenario = Scenario.from_package(package, scoring="valley")
    path, faction = tmp_path / "route.sqlite", "mabang"
    with closing(Session(scenario, path)) as session:
        session.take_control(faction, "rules")
        session.set_clock(False)

        def move(key, target, replaces="", route=None):
            view = session.view(faction)
            wagon = view["units"]["mabang:wagon:1"]
            terms = {"target": target}
            if route:
                terms["route"] = route
            session.submit(faction, "player", Command(
                command_id=key, action="move", object_id=wagon["id"], parameters=terms, replaces=replaces,
                if_version=wagon["version"], controller_epoch=view["control"][faction]["epoch"],
            ))
            session.advance(1)
            assert session.game.state.receipts[f"{faction}/{key}"].status == "accepted"

        move("to-town", "C", route=["M-F", "F-C"])
        affected = session.set_road_obstruction("F-C", True)
        session.set_road_obstruction("T-C", True)
        move("to-quarry", "W", replaces="to-town")
        session.set_controller(faction, "rules")
        session.advance(scenario.season_seconds)

    report = inspect_playtest(Replay.read(path), faction)
    change, = report["valley"]["orders_after_pressure"]
    assert change["preceding_event"]["receipt"] == affected
    assert change["accepted_order"]["replaces"] == "to-town"
    assert report["valley"]["player_controlled_at_close"] is False
    assert report["valley"]["season_honors"]["honors"].keys() == {"commerce", "defense", "works"}
    assert report["season_result"]["receipt"] > change["accepted_order"]["receipt"]


def test_valley_report_measures_overlapping_garrisons_and_distinguishes_observed_replay_intent(tmp_path):
    path = tmp_path / "two-posts.sqlite"
    package = Path(__file__).resolve().parents[1] / "worlds" / "three_banners"
    scenario = Scenario.from_package(package, scoring="valley")
    side = "mabang"
    with closing(Session(scenario, path)) as session:
        session.take_control(side, "rules")
        session.set_clock(False)

        def order(unit_id, action, terms):
            unit = session.game.state.squads[unit_id]
            command = Command(command_id=f"pilot-{action}-{unit_id}", action=action, object_id=unit_id,
                              if_version=unit.version, controller_epoch=session.game.state.control[side].epoch,
                              parameters=terms)
            session.submit(side, "player", command)

        order("mabang:guard:1", "guard", {"target": "F"})
        order("mabang:worker:1", "train", {"kind": "guard"})
        session.advance(scenario.units["guard"].training_seconds + 2)
        order("mabang:guard:2", "guard", {"target": "W"})
        session.advance(400)
    replay = Replay.read(path)
    report = inspect_playtest(replay, side, repeat_context="self_initiated")
    assert report["scoring"] == "valley"
    progress = report["valley"]["first_pair_progress"]
    assert (progress["main"], progress["other"], progress["seconds"]) == ("F", "W", 1)
    assert report["valley"]["repeat_context"] == "self_initiated"
    assert report["valley"]["first_foreign_use"] is None
    rival = inspect_playtest(replay, "stone")
    assert rival["valley"]["first_pair_progress"] is None
    assert rival["valley"]["repeat_context"] == "unrecorded"
