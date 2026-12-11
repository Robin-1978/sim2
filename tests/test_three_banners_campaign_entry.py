from concurrent.futures import Future
from contextlib import closing
import os
from pathlib import Path
import subprocess

import pytest

from sim2.api.play_session import rts_save_slot
from sim2.bridge.rts.models import ModelCommanders, Planning
from sim2.bridge.rts.rules import RulesCommander
from sim2.platform.rts.service import Session
from sim2.platform.rts.state import RuleError
from sim2.world.rts.scenario import Scenario
from worlds import world_path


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
    legacy = original.model_copy(update={"camp_orders": None})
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
