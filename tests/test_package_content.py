from contextlib import closing
from pathlib import Path
from shutil import copytree

import pytest
import yaml

from sim2.api.service import ControlService
from sim2.api.text import TextWorldSession
from sim2.bootstrap.service import (
    create_instance, describe_config, load_yaml, validate_config, world_package_template, write_world_package_from_template,
)
from worlds import world_path


def test_one_product_row_reaches_player_and_settles_at_the_shop(tmp_path):
    package = copytree(world_path("gate_town"), tmp_path / "town")
    retail = package / "content/retail.yaml"
    with retail.open("a", encoding="utf-8") as stream:
        stream.write("    - {id: buy_test_grain, label: 一小袋谷, item: grain, stock: reed_grain, price: 11}\n")
    db = create_instance(package, "test", tmp_path)
    with closing(ControlService(db)) as service:
        assert service.enter_player("hero", "entrepreneur", "旅人")["status"] == "accepted"
        platform = service.platform
        repo = platform.store.repositories
        player = repo.entities.get_agent("hero")
        before = repo.metadata.world_properties()
        assert "buy_test_grain" in player["initial_bt_ids"]
        session = TextWorldSession(platform, player_id="hero")
        assert session.execute("do behavior:buy_test_grain").startswith("status=accepted")
        session.execute("wait 90")
        after = repo.metadata.world_properties()
        buyer = repo.entities.get_agent("hero")
        assert buyer["initial_state"]["location_id"] == "reed_bank"
        assert buyer["inventory"]["grain"] == player["inventory"].get("grain", 0) + 1
        assert buyer["inventory"]["coin"] == player["inventory"]["coin"] - 11
        assert after["reed_grain"] == before["reed_grain"] - 1
        assert after["reed_cash"] == before["reed_cash"] + 11


def test_layout_adds_a_slot_and_round_trips_through_flat_package(tmp_path):
    package = copytree(world_path("gate_town"), tmp_path / "town")
    furniture = package / "content/furniture.yaml"
    source = yaml.safe_load(furniture.read_text())
    source["slots"]["garden"] = "院里"
    furniture.write_text(yaml.safe_dump(source, allow_unicode=True))
    template = world_package_template(package)
    entries = template["rules"]["action_catalogs"]["inn_furnishings"]
    new = {row["id"]: row for row in entries if row["id"].endswith("_garden")}
    assert len(new) == 10
    place = new["place_bench_garden"]
    assert place["label"] == "把木长凳摆到院里"
    assert "world.inn_lamp_position != 'garden'" in place["requires"]
    assert new["move_lamp_garden"]["effects"][-1]["data"]["slot"] == "garden"
    assert "content" not in template["world"]["package"]
    flat = write_world_package_from_template(template, tmp_path / "flat")
    assert validate_config(flat)["valid"]
    saved = world_package_template(flat)
    for key in ("actions", "behavior_trees", "rules", "player_template"):
        assert saved[key] == template[key]


@pytest.mark.parametrize(("sources", "fragment", "error"), [
    ({"actions": ["../outside.yaml"]}, None, "declared YAML"),
    ({"actions": ["fragment.yaml"]}, {"actions": [3]}, "mapping"),
    ({"placements": ["fragment.yaml"]}, {"slots": {}}, "items"),
    ({"rules": ["fragment.yaml"]}, {"needs": {}}, "duplicate rule section needs"),
    ({"accidental": []}, None, "accidental"),
])
def test_invalid_source_returns_a_validation_report(tmp_path, sources, fragment, error):
    manifest = {"config_version": "1", "files": ["rules.yaml"]}
    rules = {"needs": {}}
    if "actions" in sources:
        (tmp_path / "actions.yaml").write_text(yaml.safe_dump({"includes": sources["actions"]}))
    elif "rules" in sources:
        rules["includes"] = sources["rules"]
    elif "placements" in sources:
        rules["placements"] = sources["placements"]
    else:
        manifest["content"] = sources
    (tmp_path / "rules.yaml").write_text(yaml.safe_dump(rules))
    if fragment is not None:
        (tmp_path / "fragment.yaml").write_text(yaml.safe_dump(fragment))
        manifest["files"].append("fragment.yaml")
    (tmp_path / "manifest.yaml").write_text(yaml.safe_dump(manifest))
    report = describe_config(tmp_path)
    assert not report["valid"]
    assert any(error in reason for reason in report["errors"])


def test_retail_uses_world_supplied_currency_and_explicit_player_access(tmp_path: Path):
    source = {"currency": "credits", "minutes": 7, "shops": {"orbital_dock": {"account": "station_fund", "products": [
        {"id": "get_cell", "label": "Oxygen cell", "item": "cell", "stock": "dock_cells", "price": 3, "pack": 2},
    ]}}}
    (tmp_path / "retail.yaml").write_text(yaml.safe_dump(source))
    (tmp_path / "manifest.yaml").write_text("content: {retail: [retail.yaml]}\nfiles: [retail.yaml]\n")
    action, = load_yaml(tmp_path, "actions.yaml", {})["actions"]
    assert action["duration"] == {"minutes": 7}
    assert action["costs"]["reserve"] == {"credits": {"scope": "agent", "formula": "3"},
                                          "dock_cells": {"scope": "world", "formula": "2"}}
    assert action["effects"][1]["resource_id"] == "station_fund"
    assert not load_yaml(tmp_path, "player_template.yaml", {}).get("initial_bt_ids")


@pytest.mark.parametrize("minutes", [0, -1, True, "2"])
def test_item_kind_rejects_invalid_duration(minutes):
    from sim2.world.action_variants import bind_action_kind

    with pytest.raises(ValueError, match="positive integer"):
        bind_action_kind({"id": "use_item", "variants": {"drink": {"minutes": minutes}}}, {"kind": "drink"})
