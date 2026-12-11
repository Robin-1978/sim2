from contextlib import closing

import pytest
import yaml
from worlds import world_path

from sim2.api.authoring import AuthoringService
from sim2.bridge.rts.openings import create_opening
from sim2.platform.instances.service import describe_config, validate_config
from sim2.platform.instances.template_validation import validate_world_template
from sim2.platform.rts.service import Session
from sim2.world.rts.scenario import Scenario


@pytest.mark.parametrize("world", ["three_banners", "three_banners_reed_delta", "three_banners_red_pass",
                                    "three_banners_tea_pass"])
def test_editor_reads_authored_rts_sources_and_preserves_optional_scoring(world):
    package = world_path(world)
    result = AuthoringService().open_package(package, trusted=True)
    assert result["status"] == "passed"
    scenario = yaml.safe_load(result["package_files"]["rts.yaml"])
    assert result["template"]["scenario"] == scenario and "valley" in scenario
    report = describe_config(package)
    assert report["counts"]["edges"] == len(scenario["edges"]) and report["counts"]["units"] == 3
    if program := scenario.get("camp_orders"):
        from sim2.world.rts.camp import CampProgram
        program = CampProgram.model_validate(program).model_dump()
        assert report["counts"]["actions"] == len(program["actions"])
        trees = program["behavior_trees"]
        assert report["counts"]["behavior_trees"] == len(trees)
        assert report["counts"]["selector_branches"] == sum(map(len, trees.values()))
    else:
        assert "behavior_trees" not in report["counts"]
    assert report["valid"]


@pytest.mark.parametrize("source", [True, False])
def test_exported_tea_opening_uses_the_edited_price_in_game(tmp_path, source):
    service = AuthoringService()
    result = service.open_package(world_path("three_banners_tea_pass"), trusted=True)
    template = result["template"]
    assert len(template["fair"]["lots"]) == 20 and len(template["openings"]["openings"]) == 2
    template["fair"]["bids"]["cash"]["seconds"] = 13
    if source:
        files = result["package_files"].copy()
        files["tea_fair.yaml"] = yaml.safe_dump(template["fair"], allow_unicode=True)
        draft = {"package_files": files}
    else:
        draft = template
    export = service.export(draft)
    assert export["status"] == "passed" and set(export["files"]) == set(result["package_files"])
    for name, content in export["files"].items():
        (tmp_path / name).write_text(content, encoding="utf-8")
    assert validate_config(tmp_path)["valid"]
    scenario = Scenario.from_package(tmp_path, scoring="valley")
    save = tmp_path / "play.sqlite"
    create_opening(tmp_path, "east_detour", save, scoring="valley")
    with closing(Session(scenario, save)) as session:
        session.set_clock(False)
        session.advance(12)
        assert session.view("mabang")["fair"]["lots"][0]["bids"]["cash"]["seconds"] == 13
    assert service.smoke(draft)["smoke"]["world_second"] == 60


def test_opening_rejects_an_undeclared_fair_source():
    service = AuthoringService()
    template = service.open_package(world_path("three_banners_tea_pass"), trusted=True)["template"]
    template["openings"]["fair"] = "undeclared.yaml"
    assert not validate_world_template(template)["valid"]
