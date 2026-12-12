from concurrent.futures import Future
from contextlib import closing
import os
from pathlib import Path
import subprocess

import pytest

from sim2.api.play_session import rts_save_slot
from sim2.bridge.rts.competition import Competition
from sim2.bridge.rts.models import ModelCommanders, Planning
from sim2.bridge.rts.openings import create_opening
from sim2.bridge.rts.rules import RulesCommander
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import RuleError
from sim2.world.rts.scenario import Scenario
from worlds import world_path


def test_tea_pass_last_second_of_trade_depends_on_when_the_road_clears(tmp_path):
    """Replay the two real delivery orders and move recruitment by one second."""
    from scripts.check_three_banners_tea_fair import check_receipt, order
    from sim2.platform.rts.persistence import Replay

    package = world_path("three_banners_tea_pass")
    scenario = Scenario.from_package(package, scoring="valley")
    start = tmp_path / "east.sqlite"
    create_opening(package, "east_detour", start, scoring="valley")
    worker = "mabang:worker:1"
    relief = dict(source="M", target="F", amount=1, resource="grain", recipient="mabang:guard:1", already_loaded=False)
    with closing(Session(scenario, start)) as session:
        sim = Competition(session)
        order(session, "mabang:guard:2", "guard", target="F")
        order(session, worker, "camp_order", order="provision")
        session.set_clock(False)
        sim.advance(585 - 397)
        order(session, worker, "haul", **relief)
        sim.advance(840 - 585)
        order(session, worker, "camp_order", order="reserve")
        sim.advance(1130 - 840)
        order(session, "mabang:wagon:1", "claim", order="order:2", route=["M-F", "F-C"], return_node="M")
        sim.advance(1549 - 1130)
    for delay in (0, 1):
        branch = tmp_path / f"delay-{delay}.sqlite"
        Replay.read(start).fork(1549, branch)
        with closing(Session(scenario, branch)) as session:
            sim = Competition(session)
            if delay:
                sim.advance(delay)
            recruit = order(session, worker, "train", kind="guard", rally="F")
            sim.advance(1760 - 1549 - delay)
            supply = order(session, worker, "haul", **relief)
            sim.complete_season()
            check_receipt(session, recruit)
            check_receipt(session, supply)
            view = session.view("mabang")
            orders = [view["orders"][f"order:{i}"] for i in (1, 2)]
            assert [o["delivered"] for o in orders] == [793, 1526]
            cutoff = view["season_end"] - view["stable_route_seconds"]
            assert all(o["open_since"] == cutoff + delay for o in orders)
            book = view["books"][0]
            assert book["winner"] == ("" if delay else "mabang")
            assert book["standings"]["mabang"]["reason"] == ("continuously_operating_route" if delay else "")


def test_launcher_resolves_a_relative_save_before_godot_changes_directory(tmp_path):
    root = Path(__file__).resolve().parents[1]
    binary = tmp_path / "godot"
    binary.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
    binary.chmod(0o755)
    args = subprocess.check_output([root / "scripts/three-banners", "play", "--headless", "--db", "demo save.sqlite"],
                                   env={**os.environ, "THREE_BANNERS_GODOT": str(binary)}, text=True).splitlines()
    assert args[-2:] == ["--db", str(root / "demo save.sqlite")]


def test_two_live_windows_cannot_overwrite_one_campaign(tmp_path):
    save = tmp_path / "campaign.sqlite"
    with rts_save_slot(save), rts_save_slot(tmp_path / "another.sqlite"):
        with pytest.raises(SystemExit, match="already open"), rts_save_slot(save):
            pass
    with rts_save_slot(save):
        pass


@pytest.mark.parametrize("map_id", ["three_banners", "three_banners_reed_delta", "three_banners_red_pass", "three_banners_tea_pass"])
def test_map_and_rule_survive_resume_and_cannot_cross_save_slots(tmp_path, map_id):
    original = Scenario.from_package(world_path("three_banners"))
    legacy = original.model_copy(update={
        "camp_orders": None, "transfer_seconds_by_resource": {}, "production_seconds_by_resource": {},
    })
    assert original.fingerprint != legacy.fingerprint
    assert legacy.fingerprint == "2f4d5ad7eb4b1df0c37799489f984eb4fbb8572fdd8789887df10f246225e885"
    selected = Scenario.from_package(world_path(map_id), scoring="assurance")
    assert not Scenario.from_package(world_path(map_id), scoring="freight").assurance_enabled
    path = tmp_path / "campaign.sqlite"
    with closing(Session(selected, path)) as first:
        epoch = first.world_epoch
    with closing(Session(original, path, use_saved_scenario=True)) as resumed:
        for view in (resumed.view("stone"), resumed.view(observer=True)):
            assert (view["map_id"], view["world_epoch"], view["assurance"]["enabled"]) == (map_id, epoch, True)
    with pytest.raises(RuleError, match="rts_scenario_changed"):
        Session(original, path)


def test_continue_delta_restores_the_prepositioning_saved_with_the_campaign(tmp_path):
    current = Scenario.from_package(world_path("three_banners_reed_delta"))
    side = current.factions["mabang"]
    former = side.model_copy(update={"stock": {"M": {"grain": 6, "wood": 4}}})
    previous = current.model_copy(update={"factions": {**current.factions, "mabang": former}})
    assert previous.fingerprint != current.fingerprint
    path = tmp_path / "delta.sqlite"
    with closing(Session(previous, path)) as first:
        epoch = first.world_epoch
        first.set_clock(False)
        first.advance(17)
        first.set_clock(True)
    with closing(Session(current, path, use_saved_scenario=True)) as resumed:
        view = resumed.view("mabang")
        assert (view["world_epoch"], view["world_second"], view["assurance"]["enabled"]) == (epoch, 17, True)
        assert view["stocks"]["M"]["wood"] == 4 and view["stocks"]["F"].get("wood", 0) == 0
        assert resumed.game.scenario.fingerprint == previous.fingerprint


def test_commanders_use_offered_assurance_terms_and_versions():
    contract = {"id": "assurance:1", "version": 4, "order": "order:2", "unit": "lantern:wagon:1",
                "edge": "F-C", "project": "", "state": "offered", "sponsor": "mabang"}
    accept = {"action": "accept_assurance", "object_id": contract["id"], "parameters": {}, "if_version": 4}
    terms = {"enabled": True, "contracts": {contract["id"]: contract}, "actions": [accept], "quotes": []}
    wagon = {"id": contract["unit"], "job": {"route": ["W-F", "F-C"]}}
    view = {"units": {wagon["id"]: wagon}, "faction": "lantern", "assurance": terms}
    assert RulesCommander.assurance_choices(view) == [accept]
    wagon["job"]["route"] = ["W-T", "T-C"]
    assert not RulesCommander.assurance_choices(view)
    context = {"units": [wagon], "permits": [], "exchanges": [], "projects": {}, "road_map": {}, "nodes": {},
               "assurance": terms}
    turn = Planning("commander", "lantern", 10, 1, 0, context, Future())
    commands, screened = ModelCommanders._commands(turn, [
        {**accept, "parameters": {"edge": "T-C"}}, {**accept, "if_version": 998},
        {"action": "reroute", "object_id": wagon["id"], "parameters": {"target": "C", "route": ["T-C"]}},
    ])
    assert [(command.action, command.if_version) for command in commands] == [("accept_assurance", 4)]
    assert [item["reason"] for item in screened] == ["unavailable_assurance_terms", "reroute_accepts_route_and_permit_only"]
