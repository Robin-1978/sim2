from contextlib import closing
from pathlib import Path
from shutil import copytree

import pytest
import yaml

from sim2.api.service import ControlService
from sim2.api.text import TextWorldSession
from sim2.behavior.bindings import expand_behavior_binding
from sim2.bootstrap.families import bind_row
from sim2.bootstrap.manifest import asset_files, declared_files, yaml_sources
from sim2.bootstrap.package import compile_package, semantic_plan
from sim2.bootstrap.service import (
    _package_behavior_definitions, create_instance, describe_config, load_yaml, validate_config, world_package_template, write_world_package_from_template,
)
from test_gate_town import cash_total
from worlds import world_path


def test_one_product_row_reaches_player_and_settles_at_the_shop(tmp_path):
    package = copytree(world_path("gate_town"), tmp_path / "town")
    book = package / "economy/goods.yaml"
    source = yaml.safe_load(book.read_text())
    source["retail"]["shops"]["reed_bank"]["products"].append({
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
    furniture = package / "economy/inn.yaml"
    source = yaml.safe_load(furniture.read_text())
    source["inn_furnishings"]["slots"]["garden"] = "院里"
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
    routes = package / "economy/freight.yaml"
    table = yaml.safe_load(routes.read_text())
    table["freight_routes"]["rows"]["kitchen_fuel"].update(units=2, payment=91, wage=25)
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


def test_manifest_separates_yaml_sources_from_assets():
    legacy = {"files": ["rules.yaml", "assets/cover.webp"]}
    assert yaml_sources(legacy) == ["rules.yaml"]
    assert asset_files(legacy) == ["assets/cover.webp"]
    assert declared_files(legacy) == ["rules.yaml", "assets/cover.webp"]

    current = {"format_version": 2, "sources": ["rules.yaml"], "files": ["assets/cover.webp"]}
    assert yaml_sources(current) == ["rules.yaml"]
    assert asset_files(current) == ["assets/cover.webp"]
    assert declared_files(current) == ["rules.yaml", "assets/cover.webp"]


def test_format_two_rejects_yaml_in_files_and_requires_sources(tmp_path):
    package = copytree(world_path("starter_village"), tmp_path / "package")
    manifest_path = package / "manifest.yaml"
    manifest = yaml.safe_load(manifest_path.read_text())
    assert manifest["format_version"] == 2
    assert not any(str(name).endswith(".yaml") for name in manifest.get("files", []))
    assert describe_config(package)["valid"] is True

    manifest["files"] = [*manifest.get("files", []), "rules.yaml"]
    manifest_path.write_text(yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False))
    report = describe_config(package)
    assert report["valid"] is False
    assert any("manifest.files holds assets" in error for error in report["errors"])

    manifest.pop("files")
    manifest["sources"] = [*manifest["sources"], "cover.webp"]
    manifest_path.write_text(yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False))
    report = describe_config(package)
    assert report["valid"] is False
    assert any("manifest.sources accepts YAML files only" in error for error in report["errors"])

    manifest.pop("sources")
    manifest_path.write_text(yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False))
    report = describe_config(package)
    assert report["valid"] is False
    assert any("manifest.sources must list" in error for error in report["errors"])


def test_generated_package_uses_format_two_sources(tmp_path):
    from test_world_authoring import orbital_template

    package = write_world_package_from_template(orbital_template(), tmp_path / "generated")
    manifest = yaml.safe_load((package / "manifest.yaml").read_text())
    assert manifest["format_version"] == 2
    assert manifest["content_version"] == manifest["config_version"]
    assert "rules.yaml" in manifest["sources"]
    assert "files" not in manifest
    assert describe_config(package)["valid"] is True


def test_bind_row_binds_merged_details_and_allows_explicit_override():
    bound = bind_row(
        {"merge": "details", "label": "load", "purpose": "stage purpose"},
        {"details": {"summary": "route with ${units} units", "purpose": "route purpose"}, "units": 2},
    )
    assert bound == {"summary": "route with 2 units", "purpose": "stage purpose", "label": "load"}


def test_freight_routes_carry_structured_decision_facts():
    offers = {offer["id"]: offer for offer in load_yaml(world_path("gate_town"), "intents.yaml", {})["offers"]}
    load = offers["carry_grain"]
    facts = load["decision_facts"]
    assert facts["kind"] == "freight" and facts["stage"] == "load"
    assert facts["route"] == {"from": "reed_fields", "to": "river_kitchen"}
    assert (facts["units"], facts["unit_label"], facts["payment"], facts["wage"], facts["supplier_payment"]) == (2, "谷", 90, 20, 70)
    assert load["purpose"]
    assert load["success_results"] == ["货物已装车，托管款已预留"]
    assert load["failure_results"] == ["货物未装车，托管款未预留"]

    resume = offers["carry_grain_resume"]
    assert resume["decision_facts"]["stage"] == "receive"
    assert resume["success_results"] == ["货物已入仓，承运人拿到工钱，供货方按配置结款"]
    returned = offers["carry_grain_return"]
    assert returned["decision_facts"]["stage"] == "return"
    assert returned["success_results"] == ["货物已退回，托管款已退回"]
    assert returned["purpose"].startswith("线路无法完成")


def test_freight_decision_view_projects_route_why_now_and_history(tmp_path):
    db = create_instance(world_path("gate_town"), "projection", tmp_path)
    with closing(ControlService(db)) as service:
        assert service.enter_player("hero", "entrepreneur", "旅人")["status"] == "accepted"
        view = service.platform.decision_view("hero")
        rows = [*view.get("executable_behaviors", []), *view.get("blocked_behaviors", [])]
        row = next(item for item in rows if item.get("ref") == "behavior:carry_grain")
        assert row["summary"] == "线路：芦田药圃到河滩炊坊，2 份谷；总款 90 分，承运 20 分，供货方 70 分。"
        assert row["why_now"]
        assert "低于补货线" in row["why_now"][0]
        assert row["history"]
        assert row["cost"] == ["芦田谷仓预留 2 份谷", "炊坊现款预留 90 分"]
        assert row["impact"] == ["承运人装入 2 份谷", "运单托管收到 90 分"]


def test_offer_semantic_report_lists_thin_visible_offers():
    config = describe_config(world_path("gate_town"))
    report = config["offer_semantics"]
    assert report["total"] == config["counts"]["offers"]
    assert report["complete"] >= 44
    gaps = {gap["id"]: gap["missing"] for gap in report["gaps"]}
    assert "carry_grain" not in gaps
    assert "carry_reed_grain" not in gaps
    assert "carry_reed_fuel" not in gaps
    assert "carry_bay_cloth" not in gaps
    assert "buy_water" not in gaps
    assert "ask_pump_lesson_first" not in gaps
    assert "buy_fair_tool" in gaps
    assert "summary" in gaps["buy_fair_tool"]


def test_retail_products_carry_llm_decision_semantics():
    offers = {offer["id"]: offer for offer in load_yaml(world_path("gate_town"), "intents.yaml", {})["offers"]}
    water = offers["buy_water"]
    assert water["summary"].startswith("在水庭公仓按当前水价")
    assert water["purpose"]
    assert water["success_results"] == ["净水已交付，水价已入公账"]
    cloth = offers["buy_cloth"]
    assert "1 至 24 卷" in cloth["summary"]
    assert cloth["failure_results"]


def test_executable_behavior_lines_render_projection_fields():
    from sim2.prompting.sections_character import executable_behavior_lines

    lines = executable_behavior_lines({
        "executable_behaviors": [{
            "choice": "给炊坊运谷",
            "summary": "线路：芦田药圃到河滩炊坊，2 份谷；总款 90 分，承运 20 分，供货方 70 分。",
            "why_now": ["炊坊用谷当前 4，低于补货线 5；本单可补 2 份谷。"],
            "history": ["尚无同类执行记录。"],
            "purpose": "把货源库存装车并预留本单托管。",
        }],
        "behavior_full_choices": 5,
    })
    rendered = "\n".join(lines)
    assert "why_now: 炊坊用谷当前 4" in rendered
    assert "history: 尚无同类执行记录。" in rendered


def test_format_two_cannot_read_unlisted_documents(tmp_path):
    package = copytree(world_path("starter_village"), tmp_path / "package")
    manifest_path = package / "manifest.yaml"
    manifest = yaml.safe_load(manifest_path.read_text())
    manifest["sources"].remove("agents.yaml")
    manifest_path.write_text(yaml.safe_dump(manifest))
    assert load_yaml(package, "agents.yaml", {}) == {}
    assert validate_config(package)["errors"] == ["undeclared_sources: agents.yaml"]


def test_package_plan_detects_ordered_and_nested_changes():
    before = {"world": {"properties": {"stock": 1}}, "rules": {"priorities": [{"id": "a"}, {"id": "b"}]}}
    after = {"world": {"properties": {"stock": 2}}, "rules": {"priorities": [{"id": "b"}, {"id": "a"}]}}
    plan = semantic_plan(before, after)
    assert plan["status"] == "changed"
    assert plan["changes"] == ["rules.priorities.$order", "world.properties.stock"]


def test_domain_sources_preserve_freight_row_provenance():
    package = compile_package(world_path("gate_town"))
    assert package.valid
    assert package.source_for("offers", "ask_pump_lesson_first")["file"] == "economy/pump_lessons.yaml"
    assert package.source_for("offers", "carry_grain")["path"] == "freight_routes.rows.grain"
    assert package.source_for("action_variants", "freight_receive.grain")["file"] == "economy/freight.yaml"
    assert package.source_for("objects", "parcel_kitchen_grain")["path"] == "freight_routes.rows.grain"
    assert package.source_for("resources", "carry_grain_escrow")["path"] == "freight_routes.rows.grain"
    assert package.source_for("grants", "carry_grain_return")["path"] == "freight_routes.rows.grain"
    assert package.source_for("offers", "bring_fair_herbs")["file"] == "story/errands.yaml"
    assert package.source_for("positions", "inn_supply_duty")["file"] == "people.yaml"
    assert package.source_for("contracts", "inn_supply")["file"] == "people.yaml"
    product = package.source_for("offers", "buy_water")
    assert product == package.source_for("action_variants", "buy_goods.buy_water")
    assert product["file"] == "economy/goods.yaml"


def test_people_document_can_use_a_domain_section(tmp_path):
    source = world_path("gate_town")
    root = copytree(source, tmp_path / "package")
    people_path = root / "people.yaml"
    manifest_path = root / "manifest.yaml"
    people = yaml.safe_load(people_path.read_text())
    manifest = yaml.safe_load(manifest_path.read_text())
    people["roles_and_contracts"] = {key: people.pop(key) for key in ("positions", "cast", "contracts")}
    manifest["documents"]["people.yaml"] = "people.yaml#roles_and_contracts"
    people_path.write_text(yaml.safe_dump(people, allow_unicode=True))
    manifest_path.write_text(yaml.safe_dump(manifest, allow_unicode=True))

    compiled = compile_package(root)
    assert compiled.valid, compiled.validation["errors"]
    assert compiled.semantic_hash == compile_package(source).semantic_hash
    assert compiled.source_for("positions", "inn_supply_duty")["path"] == "roles_and_contracts.positions.inn_supply_duty"


def test_create_and_upgrade_use_the_compiled_snapshot(tmp_path, monkeypatch):
    import sim2.bootstrap.service as bootstrap
    from sim2.persistence.store import WorldStore

    root = copytree(world_path("starter_village"), tmp_path / "package")
    compiled = compile_package(root)
    assert compiled.valid
    monkeypatch.setattr(bootstrap, "compile_world_package", lambda _: compiled)
    (root / "agents.yaml").unlink()
    db = create_instance(root, "test", tmp_path)
    assert bootstrap.upgrade_instance(root, db)["config_hash"] == compiled.source_hash
    with closing(WorldStore(db)) as store:
        build = store.repositories.metadata.get("package_build")
        assert build["semantic_hash"] == compiled.semantic_hash
        assert {agent["id"] for agent in store.repositories.entities.list_agents()} == {
            row["id"] for row in compiled.template["agents"]
        }


@pytest.mark.parametrize("legacy", [False, True])
def test_upgrade_rejects_another_world_without_changing_the_save(tmp_path, legacy):
    import sqlite3
    import subprocess
    import sys

    from sim2.bootstrap.service import upgrade_instance
    from sim2.persistence.store import WorldStore

    source = world_path("starter_village")
    db = create_instance(source, "test", tmp_path)
    with closing(WorldStore(db)) as store:
        if legacy:
            with store.transaction():
                store.repositories.metadata.set("package_build", None)
        before = list(store.connection.iterdump())
    with closing(sqlite3.connect(db)) as connection:
        connection.execute("PRAGMA journal_mode = DELETE")
    original_bytes = db.read_bytes()
    with pytest.raises(ValueError, match="Cannot upgrade world 'starter_village'.*social_authority_probe"):
        upgrade_instance(world_path("social_authority_probe"), db)
    if not legacy:
        script = Path(__file__).parents[1] / "scripts" / "upgrade_instance.py"
        result = subprocess.run(
            [sys.executable, str(script), "--world", str(world_path("social_authority_probe")),
             "--instance-id", "test", "--runtime-root", str(tmp_path)],
            capture_output=True, text=True, check=False,
        )
        assert result.returncode == 1
        assert result.stderr.startswith("Upgrade rejected: Cannot upgrade world 'starter_village'")
    assert db.read_bytes() == original_bytes
    with closing(WorldStore(db)) as store:
        assert list(store.connection.iterdump()) == before
    assert upgrade_instance(source, db)["status"] == "ok"


def test_legacy_package_without_world_id_upgrades_from_its_recorded_directory(tmp_path):
    from sim2.bootstrap.service import upgrade_instance

    source = copytree(world_path("starter_village"), tmp_path / "legacy")
    manifest_path = source / "manifest.yaml"
    manifest = yaml.safe_load(manifest_path.read_text())
    del manifest["world_id"]
    manifest_path.write_text(yaml.safe_dump(manifest))
    db = create_instance(source, "legacy-save", tmp_path)
    assert upgrade_instance(source, db)["status"] == "ok"
    other = copytree(source, tmp_path / "other")
    with pytest.raises(ValueError, match="Cannot upgrade world 'legacy-save'.*other"):
        upgrade_instance(other, db)


def test_retail_fact_contract_is_shared_by_validation_and_coverage(tmp_path):
    from sim2.bootstrap.offers import offer_semantic_report

    root = copytree(world_path("gate_town"), tmp_path / "package")
    source = root / "intents.yaml"
    data = yaml.safe_load(source.read_text())
    facts = data["families"][0]["offer"]["decision_facts"]
    assert offer_semantic_report([{
        "bt": "one", "id": "sale", "label": "Sale", "purpose": "Buy a loaf",
        "success_results": ["Bread received"], "failure_results": ["No stock"],
        "decision_facts": {"kind": "retail", "location": "shop", "item": "bread", "price": 2, "stock": "bread_stock"},
    }])["complete"] == 1
    del facts["stock"]
    source.write_text(yaml.safe_dump(data, allow_unicode=True))
    report = validate_config(root)
    assert not report["valid"]
    assert any("decision_facts.retail.stock: Field required" in error for error in report["errors"])


def test_added_freight_route_registers_parcel_escrow_and_player_grants(tmp_path):
    package = copytree(world_path("gate_town"), tmp_path / "package")
    source = package / "economy/freight.yaml"
    domain = yaml.safe_load(source.read_text())
    routes = domain["freight_routes"]["rows"]
    routes["test_grain"] = {**routes["grain"], "parcel": "parcel_test_grain", "parcel_name": "试运谷", "payment": 20}
    source.write_text(yaml.safe_dump(domain, allow_unicode=True, sort_keys=False))
    db = create_instance(package, "test", tmp_path)
    with closing(ControlService(db)) as service:
        assert service.enter_player("hero", "entrepreneur", "旅人")["status"] == "accepted"
        repo = service.platform.store.repositories
        assert "carry_test_grain" in repo.entities.get_agent("hero")["initial_bt_ids"]
        assert repo.entities.get_entity("parcel_test_grain")["name"] == "试运谷"
        assert repo.metadata.world_properties()["carry_test_grain_escrow"] == 0
        session = TextWorldSession(service.platform, player_id="hero")
        opening_cash = cash_total(service)
        assert session.execute("do behavior:carry_test_grain").startswith("status=accepted")
        session.execute("wait 60")
        assert repo.metadata.world_properties()["carry_test_grain_escrow"] == 20
        assert session.execute("do behavior:carry_test_grain_return").startswith("status=accepted")
        session.execute("wait 60")
        assert repo.metadata.world_properties()["carry_test_grain_escrow"] == 0
        assert cash_total(service) == opening_cash


@pytest.mark.parametrize("while_traveling", [False, True])
def test_freight_upgrade_keeps_loaded_terms(tmp_path, while_traveling):
    from sim2.bootstrap.service import upgrade_instance

    package = copytree(world_path("gate_town"), tmp_path / "package")
    db = create_instance(package, "test", tmp_path)
    with closing(ControlService(db)) as service:
        assert service.enter_player("hero", "entrepreneur", "旅人")["status"] == "accepted"
        session = TextWorldSession(service.platform, player_id="hero")
        assert session.execute("do behavior:carry_grain").startswith("status=accepted")
        if while_traveling:
            service.platform.step()
            assert service.player_view("hero")["world_properties"]["carry_grain_escrow"] == 0
        else:
            session.execute("wait 60")
            assert service.player_view("hero")["world_properties"]["carry_grain_escrow"] == 90

    source = package / "economy/freight.yaml"
    domain = yaml.safe_load(source.read_text())
    domain["freight_routes"]["rows"]["grain"].update(payment=81, wage=25)
    source.write_text(yaml.safe_dump(domain, allow_unicode=True, sort_keys=False))
    assert upgrade_instance(package, db)["status"] == "ok"
    assert upgrade_instance(package, db)["status"] == "ok"
    with closing(ControlService(db)) as service:
        repo = service.platform.store.repositories
        actor = repo.entities.get_agent("hero")
        old_checkout, = [ref for ref in actor["initial_bt_ids"] if ref.startswith("carry_grain_resume_prior_")]
        session = TextWorldSession(service.platform, player_id="hero")
        if while_traveling:
            session.execute("wait 60")
        before = service.player_view("hero")
        assert before["world_properties"]["carry_grain_escrow"] == 90
        assert "behavior:carry_grain_resume" not in {row["ref"] for row in before["actions"]}
        assert session.execute(f"do behavior:{old_checkout}").startswith("status=accepted")
        session.execute("wait 60")
        after = service.player_view("hero")
        assert after["world_properties"]["carry_grain_escrow"] == 0
        assert after["inventory"]["coin"] == before["inventory"]["coin"] + 20
        assert after["world_properties"]["coop_cash"] == before["world_properties"]["coop_cash"] + 70
        assert not repo.entities.get_agent("hero")["initial_state"]["package_freight_grain"]

        if not while_traveling:
            with service.platform.store.transaction():
                agent = repo.entities.get_agent("hero")
                agent["initial_state"].pop("package_freight_grain")
                repo.entities.update_agent("hero", agent)
                service.platform._services["tick"].set_world_property("kitchen_grain", 1)
            assert session.execute("do behavior:carry_grain").startswith("status=accepted")
            session.execute("wait 60")
            assert repo.metadata.world_properties()["carry_grain_escrow"] == 81
            assert session.execute("do behavior:carry_grain_resume").startswith("status=accepted")
            session.execute("wait 60")
            assert repo.metadata.world_properties()["carry_grain_escrow"] == 0


@pytest.mark.parametrize("stage", ["traveling", "loaded", "repriced"])
def test_retiring_freight_closes_loading_and_preserves_old_checkout(tmp_path, stage):
    from sim2.bootstrap.service import upgrade_instance
    from sim2.persistence.store import WorldStore

    package = copytree(world_path("gate_town"), tmp_path / "package")
    source = package / "economy/freight.yaml"
    original = source.read_text()
    domain = yaml.safe_load(original)
    rows = domain["freight_routes"]["rows"]
    rows["test_grain"] = {**rows["grain"], "parcel": "parcel_test_grain", "parcel_name": "试运谷"}
    source.write_text(yaml.safe_dump(domain, allow_unicode=True, sort_keys=False))
    db = create_instance(package, "test", tmp_path)
    with closing(ControlService(db)) as service:
        service.enter_player("hero", "entrepreneur", "旅人")
        session = TextWorldSession(service.platform, player_id="hero")
        opening_cash = cash_total(service)
        assert session.execute("do behavior:carry_test_grain").startswith("status=accepted")
        if stage == "traveling":
            service.platform.step()
        else:
            session.execute("wait 60")
    if stage == "repriced":
        rows["test_grain"].update(payment=81, wage=25)
        source.write_text(yaml.safe_dump(domain, allow_unicode=True, sort_keys=False))
        upgrade_instance(package, db)

    source.write_text(original)
    if stage == "loaded":
        actions_file = package / "actions.yaml"
        original_actions = actions_file.read_text()
        assert "duration: {minutes: 3}" in original_actions
        actions_file.write_text(original_actions.replace("duration: {minutes: 3}", "duration: {minutes: 4}"))
        with closing(WorldStore(db)) as store:
            before_upgrade = list(store.connection.iterdump())
        with pytest.raises(ValueError, match="test_grain.*changes the in-transit terms"):
            upgrade_instance(package, db)
        with closing(WorldStore(db)) as store:
            assert list(store.connection.iterdump()) == before_upgrade
        actions_file.write_text(original_actions)
    assert upgrade_instance(package, db)["status"] == "ok"
    assert upgrade_instance(package, db)["status"] == "ok"
    with closing(ControlService(db)) as service:
        repo = service.platform.store.repositories
        session = TextWorldSession(service.platform, player_id="hero")
        assert repo.entities.behavior_definition("carry_test_grain") is None
        assert "test_grain" not in repo.entities.action_definition("freight_load")["variants"]
        session.execute("wait 60")
        before = repo.metadata.world_properties()
        assert before["carry_test_grain_escrow"] == 90
        actor = repo.entities.get_agent("hero")
        checkout = "carry_test_grain_return" if stage == "loaded" else "carry_test_grain_resume"
        if stage == "repriced":
            checkout, = [ref for ref in actor["initial_bt_ids"] if ref.startswith(f"{checkout}_prior_")]
        assert session.execute(f"do behavior:{checkout}").startswith("status=accepted")
        session.execute("wait 60")
        after = repo.metadata.world_properties()
        assert after["carry_test_grain_escrow"] == 0
        if stage == "loaded":
            assert after["kitchen_cash"] == before["kitchen_cash"] + 90
            assert after["coop_cash"] == before["coop_cash"]
            assert repo.entities.get_agent("hero")["inventory"]["coin"] == actor["inventory"]["coin"]
        else:
            assert after["coop_cash"] == before["coop_cash"] + 70
            assert repo.entities.get_agent("hero")["inventory"]["coin"] == actor["inventory"]["coin"] + 20
        assert cash_total(service) == opening_cash
    assert upgrade_instance(package, db)["status"] == "ok"
    with closing(ControlService(db)) as service:
        repo = service.platform.store.repositories
        assert repo.entities.behavior_definition(checkout) is None
        assert "test_grain" not in repo.entities.action_definition("freight_receive")["variants"]
        assert not repo.metadata.get("package_retired_freight")


def test_behavior_history_uses_the_actor_and_the_simulation_window(tmp_path):
    from sim2.persistence.store import WorldStore

    with closing(WorldStore(tmp_path / "world.sqlite3")) as store:
        events = store.repositories.events
        with store.transaction():
            events.append_event("behavior.completed", "hero", 1, {"behavior_id": "aged"})
            events.append_event("behavior.completed", "hero", 100, {"behavior_id": "freight"})
            events.append_event("behavior.interrupted", "hero", 101, {"behavior_id": "freight"})
            events.append_event("behavior.failed", "neighbor", 110, {"behavior_id": "freight"})
            for minute in range(1400, 1450):
                events.append_event("behavior.completed", "hero", minute, {"behavior_id": "unrelated"})
        history = events.behavior_history("hero", 1450)
        assert history["aged"]["completed"] == 0
        assert history["aged"]["last_minute"] == 1
        assert history["freight"]["completed"] == 1
        assert history["freight"]["failed"] == 0
        assert history["freight"]["interrupted"] == 1


def test_position_rebind_updates_legacy_save_without_resetting_contract(tmp_path, monkeypatch):
    from sim2.bootstrap import service as bootstrap
    from sim2.bootstrap.service import upgrade_instance
    from sim2.persistence.store import WorldStore

    package = copytree(world_path("gate_town"), tmp_path / "package")
    db = create_instance(package, "test", tmp_path)
    with closing(WorldStore(db)) as store:
        with store.transaction():
            props = store.repositories.metadata.world_properties()
            props.update(hefeng_buyer=1, hefeng_misses=2, fenghe_supper_choice=1)
            store.repositories.metadata.set("world_properties", props)

    source = package / "people.yaml"
    people = yaml.safe_load(source.read_text())
    people["positions"]["inn_supply_duty"]["members"] = ["grocer_luxian"]
    people["positions"]["kitchen_cook"]["members"].append("clerk_xuwen")
    source.write_text(yaml.safe_dump(people, allow_unicode=True, sort_keys=False))

    def fail_after_writes(*args):
        raise RuntimeError("upgrade rollback probe")

    with monkeypatch.context() as patch:
        patch.setattr(bootstrap, "_record_package_version", fail_after_writes)
        with pytest.raises(RuntimeError, match="upgrade rollback probe"):
            upgrade_instance(package, db)
    with closing(WorldStore(db)) as store:
        assert store.repositories.entities.get_agent("host_hefeng")["capabilities"]["inn_supply_duty"] == 1
        assert "restock_inn" not in store.repositories.entities.get_agent("grocer_luxian")["initial_bt_ids"]

    assert upgrade_instance(package, db)["status"] == "ok"
    assert upgrade_instance(package, db)["status"] == "ok"
    with closing(WorldStore(db)) as store:
        repo = store.repositories
        before, after = map(repo.entities.get_agent, ("host_hefeng", "grocer_luxian"))
        assert "restock_inn" not in before["initial_bt_ids"]
        assert "inn_supply_duty" not in before.get("capabilities", {})
        assert "restock_inn" in after["initial_bt_ids"]
        assert after["capabilities"]["inn_supply_duty"] == 1
        other_cook = repo.entities.get_agent("clerk_xuwen")
        assert "cook_shift" in other_cook["initial_bt_ids"]
        assert other_cook["capabilities"]["kitchen_cook"] == 1
        props = repo.metadata.world_properties()
        assert [props[key] for key in ("hefeng_buyer", "hefeng_misses", "fenghe_supper_choice")] == [1, 2, 1]
        routines = repo.metadata.get("rules")["resident_routines"]
        profile = routines["profiles"][routines["members"][after["id"]]]
        assert "restock_inn" in profile["activities"]


def test_domain_workbench_round_trips_source_assets_and_semantics(tmp_path):
    from sim2.api.authoring import AuthoringService

    service = AuthoringService(authoring_root=tmp_path)
    opened = service.open_package(world_path("gate_town"), trusted=True)
    assert opened["status"] == "passed", opened["errors"]
    manifest = yaml.safe_load(opened["package_files"]["manifest.yaml"])
    scene_artwork = opened["template"]["world"]["artwork"]
    assert not set(scene_artwork).intersection(opened["package_assets"])
    artwork = {**scene_artwork, **opened["package_assets"]}
    assert set(artwork) == set(manifest["files"])
    edited = {"package_files": opened["package_files"], "artwork": artwork}
    plan = service.plan(edited, source_path=opened["source_path"])
    assert plan["status"] == "unchanged"
    exported = service.export(edited)
    assert exported["status"] == "passed", exported
    assert exported["files"] == edited["package_files"]
    assert exported["artwork"] == artwork
    assert opened["description"]["people"]["positions"]["inn_supply_duty"]["members"] == ["host_hefeng"]


def test_gate_town_opening_trade_projection_reports_coverage(tmp_path):
    db = create_instance(world_path("gate_town"), "trade-projection", tmp_path)
    with closing(ControlService(db)) as service:
        assert service.enter_player("hero", "entrepreneur", "旅人")["status"] == "accepted"
        view = service.platform.decision_view("hero", include_diagnostics=True)
        report = view["trade_projection"]
        assert 0 < report["complete"] <= report["visible"] < report["authorized"]
        assert report["complete"] / report["visible"] >= 0.8
        retail = next(row for row in view["executable_behaviors"] if row["ref"] == "behavior:buy_tool")
        assert "145 分" in retail["why_now"][0]
        assert "库存" not in "".join(retail["why_now"])
        assert view["unavailable_behavior_diagnostics"]


def test_legacy_conversion_and_single_file_layout_preserve_semantics(tmp_path):
    from sim2.bootstrap.package import convert_legacy_package

    source = copytree(world_path("starter_village"), tmp_path / "legacy")
    manifest_path = source / "manifest.yaml"
    manifest = yaml.safe_load(manifest_path.read_text())
    files = manifest.pop("sources")
    manifest.pop("format_version")
    manifest["files"] = files
    manifest_path.write_text(yaml.safe_dump(manifest))
    converted = convert_legacy_package(source, tmp_path / "converted")
    original = compile_package(converted)
    assert original.valid
    body = {}
    mapping = {}
    for name in files:
        path = converted / name
        section = path.relative_to(converted).with_suffix("").as_posix().replace("/", "_")
        body[section] = yaml.safe_load(path.read_text())
        mapping[name] = f"domain.yaml#{section}"
        path.unlink()
    (converted / "domain.yaml").write_text(yaml.safe_dump(body, allow_unicode=True, sort_keys=False))
    (converted / "manifest.yaml").write_text(yaml.safe_dump({
        **original.manifest, "layout": "domains", "documents": mapping, "sources": ["domain.yaml"],
    }))
    merged = compile_package(converted)
    assert merged.valid, merged.validation["errors"]
    assert merged.semantic_hash == original.semantic_hash


def test_reassigned_inn_duty_and_second_cook_run_from_registered_behaviors(tmp_path):
    from sim2.intents.models import BehaviorIntent
    from test_gate_town import PLAYER, finish, inn_choice, stage_inn_actor, start

    package = copytree(world_path("gate_town"), tmp_path / "package")
    source = package / "people.yaml"
    people = yaml.safe_load(source.read_text())
    people["positions"]["inn_supply_duty"]["members"] = ["grocer_luxian"]
    people["positions"]["kitchen_cook"]["members"].append("clerk_xuwen")
    source.write_text(yaml.safe_dump(people, allow_unicode=True, sort_keys=False))
    db = create_instance(package, "people", tmp_path)
    with closing(ControlService(db)) as service:
        assert service.enter_player(PLAYER, "entrepreneur", "旅人")["status"] == "accepted"
        start(service, "open_inn")
        finish(service)
        start(service, "hire_inn_host")
        finish(service)
        inn_choice(service, "inn_operate", "open_day")
        stage_inn_actor(service, "clerk_xuwen", "south_inn")
        start(service, "visit_inn_day", "clerk_xuwen")
        before = finish(service, "clerk_xuwen")["world_properties"]

        stage_inn_actor(service, "grocer_luxian", "water_court", rested=True)
        stage_inn_actor(service, "host_hefeng", "water_court", rested=True)
        former = BehaviorIntent.from_json({"behavior_ref": "restock_inn"}, actor_id="host_hefeng")
        assert service.platform.submit_behavior(former)["status"] == "rejected"
        next_duty = BehaviorIntent.from_json({"behavior_ref": "resident_routine"}, actor_id="grocer_luxian")
        assert service.platform.submit_behavior(next_duty, configured_routine=True)["status"] == "accepted"
        after = finish(service, "grocer_luxian")["world_properties"]
        assert before["inn_day_water"] == 0 and after["inn_day_water"] == 1
        assert after["holding_inn_cash"] == before["holding_inn_cash"] - 15

        stage_inn_actor(service, "clerk_xuwen", "river_kitchen", rested=True)
        start(service, "cook_shift", "clerk_xuwen")
        cooked = finish(service, "clerk_xuwen")["world_properties"]
        assert cooked["kitchen_meals"] == after["kitchen_meals"] + 8


        repo = service.platform.store.repositories
        with service.platform.store.transaction():
            tick = service.platform._services["tick"]
            tick.set_world_property("first_stay", 2)
            tick.set_world_property("inn_guest_water", 0)
        start(service, "restock_inn", "grocer_luxian")
        assert finish(service, "grocer_luxian")["world_properties"]["inn_guest_water"] == 1

        start(service, "start_food")
        finish(service)
        stage_inn_actor(service, PLAYER, "south_inn")
        inn_choice(service, "town_market_trade", "meals_to_inn")
        receipt, = repo.events.recent_events_by_types(["town.market_delivery"])
        assert receipt["buyer_id"] == "grocer_luxian"
        assert repo.entities.relationship_strength("grocer_luxian", PLAYER, "trust") == 0.25
        start(service, "reserve_inn_meals")
        assert finish(service)["world_properties"]["inn_supply_advance_buyer"] == "grocer_luxian"


def test_legacy_inn_escrow_keeps_its_buyer_when_duty_changes(tmp_path):
    from sim2.bootstrap.service import upgrade_instance
    from test_gate_town import PLAYER, finish, stage_inn_actor, start

    package = copytree(world_path("gate_town"), tmp_path / "package")
    db = create_instance(package, "old-deposit", tmp_path)
    with closing(ControlService(db)) as service:
        assert service.enter_player(PLAYER, "entrepreneur", "旅人")["status"] == "accepted"
        stage_inn_actor(service, PLAYER, "gate_shop_plot", rested=True)
        platform = service.platform
        repo = platform.store.repositories
        with platform.store.transaction():
            world = repo.metadata.world_properties()
            initial_cash = world["inn_cash"]
            world.pop("inn_supply_counter_buyer")
            world.pop("inn_supply_advance_buyer")
            repo.metadata.set("package_positions", None)
            repo.metadata.set("world_properties", world)
            for key, value in {
                "plot_stage": 3, "plot_checkout": 1, "plot_owner": PLAYER,
                "inn_cash": initial_cash - 80, "hefeng_deposit": 80,
            }.items():
                platform._services["tick"].set_world_property(key, value)

    source = package / "people.yaml"
    people = yaml.safe_load(source.read_text())
    people["positions"]["inn_supply_duty"]["members"] = ["grocer_luxian"]
    source.write_text(yaml.safe_dump(people, allow_unicode=True, sort_keys=False))
    assert upgrade_instance(package, db)["status"] == "ok"
    with closing(ControlService(db)) as service:
        start(service, "return_counter_pledge")
        after = finish(service)["world_properties"]
        assert after["hefeng_deposit"] == 0
        assert after["inn_cash"] == initial_cash
        assert after["hefeng_last_supplier"] == "refunded"
        receipt, = service.platform.store.repositories.events.recent_events_by_types(["town.counter_refunded"])
        assert receipt["buyer_id"] == "host_hefeng"


def test_fixed_retail_price_projects_the_amount_actually_debited(tmp_path):
    package = copytree(world_path("gate_town"), tmp_path / "repriced")
    goods = package / "economy/goods.yaml"
    goods.write_text(goods.read_text().replace("price: 145", "price: 160"))
    db = create_instance(package, "repriced-tool", tmp_path)
    with closing(ControlService(db)) as service:
        service.enter_player("hero", "entrepreneur", "旅人")
        row = next(item for item in service.platform.decision_view("hero")["executable_behaviors"]
                   if item["ref"] == "behavior:buy_tool")
        assert all("160 分" in text for text in (row["choice"], row["summary"], row["why_now"][0], row["success"][0]))
        before = service.player_view("hero")["inventory"]["coin"]
        session = TextWorldSession(service.platform, player_id="hero")
        assert session.execute("do behavior:buy_tool").startswith("status=accepted")
        session.execute("wait 60")
        assert before - service.player_view("hero")["inventory"]["coin"] == 160


def test_freight_checkout_projects_in_transit_stock_and_acceptance_limit(tmp_path):
    db = create_instance(world_path("gate_town"), "empty-origin", tmp_path)
    with closing(ControlService(db)) as service:
        service.enter_player("hero", "entrepreneur", "旅人")
        platform = service.platform
        with platform.store.transaction():
            platform._services["tick"].set_world_property("grain_stock", 2)
        session = TextWorldSession(platform, player_id="hero")
        assert session.execute("do behavior:carry_grain").startswith("status=accepted")
        session.execute("wait 60")
        repo = platform.store.repositories
        assert repo.metadata.world_properties()["grain_stock"] == 0
        assert repo.metadata.world_properties()["carry_grain_escrow"] == 90
        choices = {item["ref"]: item for item in platform.decision_view("hero")["executable_behaviors"]}
        checkout = choices["behavior:carry_grain_resume"]
        assert checkout["why_now"] == [
            "本单已有 2 份谷在途，验收后结算托管 90 分。",
            "炊坊用谷当前 4，卸货前库存上限 16。",
        ]
        returned = choices["behavior:carry_grain_return"]
        assert "退货验收前库存上限 34" in returned["why_now"][1]
        assert session.execute("do behavior:carry_grain_resume").startswith("status=accepted")
        session.execute("wait 60")
        assert repo.metadata.world_properties()["carry_grain_escrow"] == 0


def test_duplicate_behavior_labels_are_unique_across_authority_statuses(tmp_path):
    from sim2.agents.tool_executor import AgentToolExecutor

    package = copytree(world_path("social_authority_probe"), tmp_path / "same-label")
    behaviors = package / "behavior_trees.yaml"
    behaviors.write_text(
        behaviors.read_text().replace("agent_label: Withdraw Resource", "agent_label: Relay Duty")
        .replace("agent_label: Take Resource", "agent_label: Relay Duty")
    )
    db = create_instance(package, "same-label", tmp_path)
    with closing(ControlService(db)) as service:
        platform = service.platform
        view = platform.decision_view("tomas")
        attemptable = [item for item in view["blocked_behaviors"] if item["attemptable"]]
        tools = AgentToolExecutor(platform, role="agent_decision", actor_id="tomas",
                                  visible_choices=[*view["executable_behaviors"], *attemptable])
        ready, = [item for item in view["executable_behaviors"] if item["ref"] == "behavior:take_resource"]
        blocked, = [item for item in attemptable if item["ref"] == "behavior:withdraw_resource"]
        assert ready["choice"] != blocked["choice"]
        catalog = tools.execute("query_behavior_catalog", {"query": "Relay Duty"})["behaviors"]
        assert {item["choice"] for item in catalog if item["selectable"]} == {ready["choice"], blocked["choice"]}
        assert tools.execute("request_behavior", {"choice": blocked["choice"]})["failed_check"] == "missing_delegation"
        assert tools.execute("request_behavior", {"choice": ready["choice"]})["status"] == "accepted"
        assert tools.raw_intent_result["behavior_ref"] == "behavior:take_resource"


def test_god_can_preview_a_world_behavior_without_a_resident(tmp_path):
    from sim2.agents.tool_executor import AgentToolExecutor

    db = create_instance(world_path("starter_village"), "world-preview", tmp_path)
    with closing(ControlService(db)) as service:
        platform = service.platform
        definition = next(item for item in platform.store.repositories.entities.get_definitions("bt_def")
                          if item.get("agent_label"))
        view = platform.decision_view("god", role="god")
        tool = next(item for item in view["tools"] if item["name"] == "preview_behavior")
        assert set(tool["parameters"]["properties"]) == {"choice"}
        executor = AgentToolExecutor(platform, role="god", actor_id="god")
        preview = executor.execute("preview_behavior", {"choice": definition["agent_label"]})
        assert preview["scope"] == "world_definition"
        assert preview["status"] == "ok"
        assert preview["definition"]["name"] == definition["agent_label"]
