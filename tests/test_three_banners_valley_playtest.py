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


def test_observation_window_counts_independent_choices_and_keeps_unknowns(tmp_path):
    from sim2.bridge.rts.openings import create_opening
    from sim2.bridge.rts.playtest import ObservationLog, measure_observations
    from worlds import world_path
    import pytest

    path = tmp_path / "east.sqlite"
    create_opening(world_path("three_banners_tea_pass"), "east_detour", path, scoring="valley")
    replay = Replay.read(path)
    trigger = next(e.id for e in replay.saved.events if e.kind == "site.contested")
    record = dict(elapsed=10, world_second=397, trigger_receipt=trigger, subject="mabang:wagon:1",
                  options=["等候", "改道"], recognized=["等候", "改道"], chosen="等候", assisted=False, note="我等渡口放行")
    unknown = {**record, "subject": "mabang:guard:2", "elapsed": 500,
               "options": ["增援", "转岗", "留营"], "recognized": None, "chosen": None}
    later = {**record, "subject": "mabang:worker:1", "elapsed": 610}
    data = dict(map_id="three_banners_tea_pass", faction="mabang", season=1, duration_seconds=615,
                decisions=[record, unknown, later])

    def count(**overrides):
        return measure_observations(ObservationLog.model_validate({**data, **overrides}), replay, "mabang", 1)

    measured = count()
    assert measured["opportunities"] == 2 and measured["remaining_to_20_observed"] == 18
    assert measured["recognized_two_or_more"] == measured["recognition_unknown"] == measured["independent_decisions"] == 1
    assert measured["width"] == {"two": 1, "three": 1, "four_or_more": 0}
    assert measured["longest_gap_seconds"] == 490
    short = count(duration_seconds=33, decisions=[{**record, "assisted": True}])
    assert short["remaining_to_20_observed"] is None and short["independent_decisions"] == 0
    assert short["assisted_decisions"] == 1 and short["longest_gap_seconds"] == 23
    assert count(duration_seconds=600, decisions=[])["longest_gap_seconds"] == 600
    with pytest.raises(ValueError, match="Repeated"):
        count(decisions=[record, record])
    with pytest.raises(ValueError, match="control"):
        count(decisions=[{**record, "world_second": 380}])
    with pytest.raises(ValueError, match="visible trigger"):
        count(decisions=[{**record, "trigger_receipt": 9999}])
