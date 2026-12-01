from contextlib import closing
from pathlib import Path
from shutil import copytree

import pytest
import yaml

from sim2.api.service import ControlService
from sim2.api.text import TextWorldSession
from sim2.behavior.bindings import expand_behavior_binding
from sim2.bootstrap.service import (
    _package_behavior_definitions, create_instance, describe_config, load_yaml, validate_config, world_package_template, write_world_package_from_template,
)
from test_gate_town import cash_total
from worlds import world_path


def test_one_product_row_reaches_player_and_settles_at_the_shop(tmp_path):
    package = copytree(world_path("gate_town"), tmp_path / "town")
    book = package / "intents/retail.yaml"
    source = yaml.safe_load(book.read_text())
    source["shops"]["reed_bank"]["products"].append({
        "id": "buy_test_grain", "label": "一小袋谷", "item": "grain", "stock": "reed_grain", "price": 11,
    })
    book.write_text(yaml.safe_dump(source, allow_unicode=True))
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
    furniture = package / "rules/inn_furnishings.yaml"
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
    for key in ("actions", "behavior_trees", "bt_templates", "offers", "travel_action", "rules", "player_template"):
        assert saved[key] == template[key]


def test_intent_fragment_drives_both_offer_and_action_terms(tmp_path):
    (tmp_path / "manifest.yaml").write_text("files: [intents.yaml, workshop.yaml]\n")
    (tmp_path / "actions.yaml").write_text("actions: [{id: craft}]\nvariant_includes: [{intent_terms: intents.yaml}]\n")
    (tmp_path / "intents.yaml").write_text("includes: [workshop.yaml]\n")
    workshop = tmp_path / "workshop.yaml"
    workshop.write_text("""
tables:
- extends: local_intents
  rows:
    saw_boards:
      label: Saw boards
      action: craft
      terms: {result: sawed, minutes: 5}
""")
    offer, = load_yaml(tmp_path, "intents.yaml", {})["offers"]
    assert offer["id"] == "saw_boards"
    assert offer["bt"] == "common.act"
    assert offer["args"]["operation"] == {"action": "craft", "params": {"kind": "saw_boards"}}
    assert "settlement" not in offer
    action, = load_yaml(tmp_path, "actions.yaml", {})["actions"]
    assert action["variants"] == {"saw_boards": {"result": "sawed", "minutes": 5}}

    workshop.write_text("tables: {misspelled: rows}\n")
    for filename in ("intents.yaml", "actions.yaml"):
        with pytest.raises(ValueError, match="workshop.yaml: tables must be a list of mappings"):
            load_yaml(tmp_path, filename, {})


@pytest.mark.parametrize(("sources", "fragment", "error"), [
    ({"actions": ["../outside.yaml"]}, None, "declared YAML"),
    ({"actions": ["fragment.yaml"]}, {"actions": [3]}, "mapping"),
    ({"placements": ["fragment.yaml"]}, {"slots": {}}, "items"),
    ({"rules": ["fragment.yaml"]}, {"needs": {}}, "duplicate rule section needs"),
    ({"resources": ["fragment.yaml"]}, {"locations": []}, "expected a resources list"),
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
    elif "resources" in sources:
        (tmp_path / "locations.yaml").write_text(yaml.safe_dump({"includes": sources["resources"]}))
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


def test_family_row_binds_both_the_action_and_its_travel_option(tmp_path):
    (tmp_path / "manifest.yaml").write_text("files: [shelves.yaml]\n")
    (tmp_path / "actions.yaml").write_text(
        "variant_includes: [{family: shelves.yaml}]\nactions: [{id: take_sample}]\n"
    )
    (tmp_path / "behavior_trees.yaml").write_text("includes: [{family: shelves.yaml}]\n")
    (tmp_path / "shelves.yaml").write_text("""
parameters: {stock: id, site: id, units: integer, checks: list}
defaults: {units: 1, checks: []}
rows:
  basalt: {stock: rock, site: lab}
  water: {stock: ice, site: freezer, units: 3, checks: [actor.mobile]}
action_variants:
  take_sample:
    requires: ["world.${stock} >= ${units}", {splice: checks}]
    reserve: {"${stock}": "${units}"}
behavior_bindings:
- id: "collect_${key}"
  at: "${site}"
  action: take_sample
  parameters: {kind: "${key}", destination: context.destination}
""")
    action, = load_yaml(tmp_path, "actions.yaml", {})["actions"]
    assert action["variants"] == {
        "basalt": {"requires": ["world.rock >= 1"], "reserve": {"rock": 1}},
        "water": {"requires": ["world.ice >= 3", "actor.mobile"], "reserve": {"ice": 3}},
    }
    options = load_yaml(tmp_path, "behavior_trees.yaml", {})["behavior_bindings"]
    assert [(o["id"], o["at"], o["parameters"]) for o in options] == [
        ("collect_basalt", "lab", {"kind": "basalt", "destination": "context.destination"}),
        ("collect_water", "freezer", {"kind": "water", "destination": "context.destination"}),
    ]


@pytest.mark.parametrize(("row", "terms", "error"), [
    ({}, {}, "missing parameters"),
    ({"quantity": True}, {}, "quantity must be integer"),
    ({"quantity": 1, "qantity": 2}, {}, "unexpected parameters"),
    ({"quantity": 1}, {"result": "${typo}"}, "unknown or malformed parameter"),
    ({"quantity": 1}, {"effects": [{"splice": "quantity"}]}, "splice requires"),
    ({"quantity": 1}, {"reserve": {"rock": 1, "${key}": 2}}, "duplicate field"),
])
def test_invalid_family_reports_source_and_row(tmp_path, row, terms, error):
    (tmp_path / "manifest.yaml").write_text("files: [samples.yaml]\n")
    (tmp_path / "actions.yaml").write_text(
        "variant_includes: [{family: samples.yaml}]\nactions: [{id: take_sample}]\n"
    )
    (tmp_path / "samples.yaml").write_text(yaml.safe_dump({
        "parameters": {"quantity": "integer"}, "rows": {"rock": row},
        "action_variants": {"take_sample": terms},
    }))
    with pytest.raises(ValueError, match=f"samples.yaml: row rock: .*{error}"):
        load_yaml(tmp_path, "actions.yaml", {})


def test_changed_freight_row_drives_text_client_loading_and_payment(tmp_path):
    package = copytree(world_path("gate_town"), tmp_path / "town")
    routes = package / "intents/freight_routes.yaml"
    table = yaml.safe_load(routes.read_text())
    table["rows"]["kitchen_fuel"].update(units=2, payment=91, wage=25)
    routes.write_text(yaml.safe_dump(table, allow_unicode=True))
    db = create_instance(package, "test", tmp_path)
    with closing(ControlService(db)) as service:
        assert service.enter_player("hero", "entrepreneur", "旅人")["status"] == "accepted"
        platform = service.platform
        with platform.store.transaction():
            platform._services["tick"].set_world_property("kitchen_fuel", 1)
        before = service.player_view("hero")
        opening_cash = cash_total(service)
        session = TextWorldSession(platform, player_id="hero")
        assert session.execute("do behavior:carry_kitchen_fuel").startswith("status=accepted")
        session.execute("wait 60")
        loaded = service.player_view("hero")
        assert loaded["inventory"]["parcel_kitchen_fuel"] == 2
        assert loaded["world_properties"]["carry_kitchen_fuel_escrow"] == 91
        assert loaded["world_properties"]["kitchen_cash"] == before["world_properties"]["kitchen_cash"] - 91
        assert session.execute("do behavior:carry_kitchen_fuel_resume").startswith("status=accepted")
        session.execute("wait 60")
        paid = service.player_view("hero")
        assert paid["world_properties"]["carry_kitchen_fuel_escrow"] == 0
        assert paid["world_properties"]["kitchen_fuel"] == 3
        assert paid["inventory"]["coin"] == before["inventory"]["coin"] + 25
        assert paid["world_properties"]["coop_cash"] == before["world_properties"]["coop_cash"] + 66
        assert cash_total(service) == opening_cash == 20000
        guide = next(entry for entry in paid["action_guide"]["entries"] if entry["ref"] == "behavior:carry_kitchen_fuel_resume")
        assert guide["terms"] == [{"place": "", "give": "2 在途炊坊柴束", "get": "25 分"}]


def test_duplicated_yaml_keys_reject_the_package_with_source_lines(tmp_path):
    path = tmp_path / "manifest.yaml"
    path.write_text("config_version: old\nconfig_version: new\n", encoding="utf-8")
    report = validate_config(tmp_path)
    assert report["errors"] == ["manifest.yaml: duplicate key 'config_version' on lines 1 and 2"]
    assert not report["valid"]
    rules = load_yaml(world_path("tidebound_commons"), "rules.yaml", {})
    assert rules["capability_progression"]["stewardship"]["max_delta"] == 0.08
    assert isinstance(rules["progression"], list)


def test_resource_row_derives_the_initial_world_quantity_and_caps(tmp_path):
    (tmp_path / "locations.yaml").write_text("""
resources:
- id: stock
  at: yard
  initial_state: {quantity: 7}
  project: true
  limits: {max: 12}
""", encoding="utf-8")
    resource, = load_yaml(tmp_path, "locations.yaml", {})["resources"]
    assert resource == {"id": "stock", "location_id": "yard", "initial_state": {"location_id": "yard", "quantity": 7}}
    assert load_yaml(tmp_path, "rules.yaml", {}) == {
        "resource_caps": {"stock": {"max": 12}}, "resource_property_projections": {"stock": "stock"},
    }
    assert load_yaml(tmp_path, "world_state.yaml", {}) == {"world_state": {"properties": {"stock": 7}}}
    (tmp_path / "world_state.yaml").write_text("world_state: {properties: {stock: 9}}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="resource stock: world_state.properties must have one declaration"):
        load_yaml(tmp_path, "world_state.yaml", {})


def test_compact_behavior_derives_departure_conditions_from_its_action(tmp_path):
    path = tmp_path / "behavior_trees.yaml"
    path.write_text("""
behavior_defaults: {version: 1, cooldown_minutes: 0, copy_label: [summary]}
behavior_trees:
- id: gather_grain
  agent_label: Gather grain
  inherit_action_conditions: true
  binding: {action_id: gather, location: yard, travel_action: travel}
""", encoding="utf-8")
    action = {"id": "gather", "preconditions": ["actor.state.location_id == 'yard'", "world.grain > 0"]}
    behavior, = _package_behavior_definitions(tmp_path, [action])
    behavior = expand_behavior_binding(behavior)
    assert behavior["summary"] == "Gather grain"
    assert behavior["entry_conditions"] == ["world.grain > 0"]
    assert behavior["nodes"] == [
        {"type": "action", "action_id": "travel", "parameters": {"location_id": "yard"}},
        {"type": "action", "action_id": "gather", "parameters": {}},
    ]


def test_workbench_exports_and_builds_a_changed_source_table(tmp_path):
    from sim2.api.authoring import AuthoringService

    service = AuthoringService(authoring_root=tmp_path)
    opened = service.open_package(world_path("night_pawnshop"), trusted=True)
    assert opened["status"] == "passed"
    files = opened["package_files"]
    files["cases.yaml"] = files["cases.yaml"].replace("pawn_price: 10", "pawn_price: 11", 1)
    source = {"package_files": files}
    exported = service.export(source)
    assert exported["status"] == "passed", exported
    assert exported["files"] == files
    smoke = service.smoke(source, minutes=1)
    assert smoke["status"] == "passed", smoke
    built = service.build_world_package(source, output="edited")
    assert built["status"] == "passed", built
    rules = load_yaml(tmp_path / "edited", "rules.yaml", {})
    pawn = rules["action_catalogs"]["trade_offers"][0]
    assert pawn["event_data"]["price"] == pawn["costs"]["reserve"]["coin"] == 11
    assert "actor.inventory.coin >= 11" in pawn["requires"]
    assert "11 枚金币" in pawn["label"]
