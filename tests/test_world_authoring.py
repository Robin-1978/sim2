from __future__ import annotations

import json
from contextlib import closing
from copy import deepcopy
from pathlib import Path

import pytest

from sim2.bridge.simulation.runner import run_simulation
from sim2.bridge.agent import AgentBridge, role_policy
from sim2.platform.instances.service import (
    create_instance,
    create_instance_from_template,
    describe_config,
    validate_world_template,
    write_world_package_from_template,
)
from sim2.platform.runtime import Platform
from sim2.bridge.prompts.renderer import render_context
from sim2.world_builder import WorldBuilderService
from sim2.world_builder.service import smoke_test_world_template


class OneChoiceProvider:
    def complete_json(self, *, system, context, tools=None, messages=None):
        return {"choice": "Stabilize Reactor", "reason": "The reactor is unstable and this is my assigned purpose."}


class BuilderProvider:
    def __init__(self, template: dict):
        self.template = template
        self.calls = []

    def complete_json(self, *, system, context, tools=None, messages=None):
        self.calls.append({"system": system, "context": context, "tools": tools, "messages": list(messages or [])})
        name = "validate_world_template" if len(self.calls) == 1 else "submit_world_template"
        return {
            "tool_calls": [{
                "id": f"builder-call-{len(self.calls)}",
                "type": "function",
                "function": {"name": name, "arguments": __import__("json").dumps({"template": self.template}, ensure_ascii=False)},
            }],
            "_usage": {"prompt_tokens": 100, "completion_tokens": 200},
        }


def orbital_template() -> dict:
    """A deliberately non-village world with unrelated ontology and needs."""

    return {
        "template_version": "orbital-lab-1",
        "world": {
            "id": "orbital_lab",
            "title": "Kepler Relay",
            "premise": "An orbital relay must survive a radiation storm.",
            "genre": "science_fiction",
            "properties": {"reactor_stability": 0.4, "solar_flux": 0.8},
            "random_seed": 17,
            "calendar": {
                "minutes_per_day": 1440,
                "day_phases": [
                    {"id": "shift", "start_minute": 360, "end_minute": 1200},
                    {"id": "quiet", "start_minute": 1200, "end_minute": 360},
                ],
            },
            "world_clock": {"start_day": 3, "start_minute": 480, "season": "storm_cycle"},
        },
        "attributes": [
            {"id": "integrity", "kind": "state", "label": "Integrity", "unit": "%", "min": 0, "max": 100, "default": 80, "vital": True, "cost_mode": "decrease", "prompt": "Higher means the chassis is intact; zero means disabled."},
            {"id": "charge", "kind": "state", "label": "Charge", "unit": "%", "min": 0, "max": 100, "default": 100, "capacity": True, "cost_mode": "decrease", "prompt": "Higher means more electrical energy is available."},
            {"id": "signal_clarity", "kind": "need", "label": "Signal clarity", "unit": "%", "min": 0, "max": 100, "default": 55, "prompt": "Higher means communication is clear and reliable."},
        ],
        "locations": [
            {"id": "docking_ring", "name": "Docking Ring", "public": True, "safe": True, "tags": ["entry"], "routes": ["reactor_bay"]},
            {"id": "reactor_bay", "name": "Reactor Bay", "public": True, "tags": ["engineering"], "routes": ["docking_ring"]},
        ],
        "objects": [
            {"id": "fusion_core", "type": "machine", "name": "Fusion Core", "initial_state": {"location_id": "reactor_bay", "status": "unstable"}},
        ],
        "capabilities": [
            {"id": "systems_engineering", "name": "Systems engineering", "description": "Diagnose and stabilize station machinery."},
        ],
        "actions": [
            {
                "id": "stabilize_reactor",
                "version": 1,
                "description": "Tune the field coils and stabilize the fusion core.",
                "parameters": {},
                "preconditions": ["actor.alive"],
                "duration": {"minutes": 4},
                "costs": {"reserve": {}, "per_minute": {"charge": 2}},
                "effects": [
                    {"type": "world_property_delta", "property": "reactor_stability", "delta": 0.1, "maximum": 1.0},
                ],
                "success": {"condition": "actor.alive", "result": "reactor_stabilized"},
                "failure": {"condition": "actor.incapacitated", "result": "unit_disabled"},
                "kind": "atomic",
                "executor": "effect_pipeline",
            },
        ],
        "behavior_trees": [
            {
                "id": "stabilize_reactor",
                "version": 1,
                "agent_label": "Stabilize Reactor",
                "summary": "Stabilize the orbital relay reactor.",
                "entry_conditions": ["actor.alive"],
                "estimated_minutes": 4,
                "success_results": ["reactor_stabilized"],
                "failure_results": ["unit_disabled"],
                "nodes": [{"type": "action", "action_id": "stabilize_reactor", "parameters": {}}],
            },
        ],
        "agents": [
            {
                "id": "unit_seven",
                "name": "Unit Seven",
                "role": "maintenance_synthetic",
                "ultimate_goal": "Keep Kepler Relay operational through the storm.",
                "traits": {"methodical": 0.9},
                "beliefs": [],
                "needs": {"signal_clarity": 55},
                "capabilities": {"systems_engineering": 0.8},
                "initial_bt_ids": ["stabilize_reactor"],
                "initial_state": {"location_id": "reactor_bay", "status": "idle", "integrity": 82, "charge": 100},
                "inventory": {},
            },
        ],
        "rules": {
            "vital_attribute": "integrity",
            "capacity_attribute": "charge",
            "fallback_behavior_ids": [],
            "needs": [{"id": "signal_clarity", "target": 80, "minimum": 0, "gamma": 1.3, "critical_threshold": 0.7, "critical_gain": 1.0}],
            "motivation_model": {"family": "hybrid_need_utility_appraisal", "no_fixed_hierarchy": True, "dimensions": ["system_integrity", "mission_progress"]},
            "minute_effects": [{"id": "signal_noise", "scope": "agent", "every_minutes": 1, "effect": {"type": "need_delta", "need": "signal_clarity", "delta": -0.01}}],
            "memory_quality": {"semantic_similarity": {"enabled": False}},
        },
        "evolution": {"agent_roles": {
            "agent_decision": {"profile": "decision", "objective": "Keep the orbital laboratory stable.", "tools": ["request_behavior", "wait"]},
        }},
        "story": {},
        "player_template": {},
        "initial_events": [{"id": "storm_arrival", "type": "storm.detected", "world_minute": 0, "payload": {"summary": "A radiation storm reaches the relay."}}],
    }


def test_completely_different_world_builds_and_runs_without_platform_changes(tmp_path: Path):
    template = orbital_template()
    assert validate_world_template(template) == {"valid": True, "errors": []}
    package = write_world_package_from_template(template, tmp_path / "orbital-package")
    description = describe_config(package)
    assert description["valid"] is True
    assert description["world_id"] == "orbital_lab"
    db_path = create_instance(package, "orbital-instance", tmp_path / "runtime")
    platform = Platform(db_path)
    try:
        agent = platform.store.repositories.entities.get_agent("unit_seven")
        assert "health" not in agent["initial_state"]
        assert "energy" not in agent["initial_state"]
        assert "satiety" not in agent["needs"]
        orbital_view = platform.decision_view("unit_seven")
        assert orbital_view["world_time"]["label"] == "Day 3, 08:00, shift, storm_cycle"
        assert "food_items" not in orbital_view
        assert "satiety_alert_threshold" not in orbital_view
        orbital_prompt = render_context(orbital_view, "Choose one behavior.")
        assert "Satiety" not in orbital_prompt
        assert "Food is inventory" not in orbital_prompt
        assert "Choose one exact visible behavior" in orbital_prompt
        assert "Platform reserves costs and applies all state changes" in orbital_prompt
        assert role_policy(platform, "agent_decision").startswith("You are the decision phase")
        prompt_turn = AgentBridge(platform, OneChoiceProvider()).run(role="agent_decision", actor_id="unit_seven")
        assert prompt_turn.result["status"] == "accepted"
        for _ in range(prompt_turn.result["remaining_minutes"]):
            platform.step()
        updated = platform.store.repositories.entities.get_agent("unit_seven")
        assert updated["initial_state"]["charge"] == 92
        assert platform.store.repositories.metadata.get("world_properties")["reactor_stability"] == 0.5
        assert updated["needs"]["signal_clarity"] < 55
        assert any(event["event_type"] == "behavior.completed" for event in platform.store.repositories.events.recent_events(limit=50))
    finally:
        platform.close()


def test_behavior_preview_applies_attribute_effects_before_the_next_action(tmp_path: Path):
    template = orbital_template()
    stabilize = template["actions"][0]
    template["world"]["properties"]["capacitor_routed"] = False
    stabilize.update(preconditions=["actor.state.charge >= 50", "world.capacitor_routed == true"], duration={"minutes": 1})
    stabilize["costs"]["per_minute"] = {}
    charge = {**deepcopy(stabilize), "id": "charge_capacitor", "preconditions": ["actor.alive"],
              "effects": [{"type": "attribute_delta", "attribute": "charge", "delta": 20},
                          {"type": "world_property_set", "property": "capacitor_routed", "value": True}]}
    template["actions"].append(charge)
    template["behavior_trees"][0]["nodes"].insert(0, {"type": "action", "action_id": charge["id"]})
    actor = template["agents"][0]
    actor["initial_state"]["charge"] = 40
    with closing(Platform(create_instance_from_template(template, "effect-preview", tmp_path))) as platform:
        view = platform.decision_view(actor["id"])
        assert "Stabilize Reactor" in [entry["choice"] for entry in view["executable_behaviors"]]
        assert platform.store.repositories.entities.get_agent(actor["id"])["initial_state"]["charge"] == 40
        assert platform.store.repositories.metadata.world_properties()["capacitor_routed"] is False
        turn = AgentBridge(platform, OneChoiceProvider()).run(role="agent_decision", actor_id=actor["id"])
        assert turn.result["status"] == "accepted", turn.result
        for _ in range(turn.result["remaining_minutes"]):
            platform.step()
        assert platform.store.repositories.entities.get_agent(actor["id"])["initial_state"]["charge"] == 60
        assert platform.store.repositories.metadata.world_properties()["reactor_stability"] == 0.5
        assert platform.store.repositories.metadata.world_properties()["capacitor_routed"] is True


def test_residents_can_run_different_configured_instances_of_the_same_workflow(tmp_path: Path):
    class Provider:
        def __init__(self, response):
            self.response = response
            self.prompts = []
            self.tool_names = []

        def complete_json(self, *, system, context, tools=None, messages=None):
            self.prompts.append(context)
            self.tool_names.append([tool["function"]["name"] for tool in tools or []])
            return self.response

    template = orbital_template()
    repair, watch = template["agents"][0], deepcopy(template["agents"][0])
    watch.update(id="unit_eight", name="Unit Eight", agent_roles={"resident_turn": "reserve_watch"})
    template["agents"].append(watch)
    template["evolution"]["agent_roles"]["agent_decision"]["default"] = True
    template["evolution"]["agent_roles"]["reserve_watch"] = {
        "profile": "decision", "objective": "Monitor the reserve and conserve charge.", "tools": ["wait"],
    }
    template["prompts"] = {"agent": {"agent_prompt": {"objectives": {"tasks": {
        "reserve_watch": {"agent_plan_selection": {"objective": "Keep the backup reserve available.",
                                                  "completion_evidence": "Reserve charge stays available."}},
    }}}}}
    repair_provider = Provider({"choice": "Stabilize Reactor", "reason": "Restore the relay."})
    watch_provider = Provider({"intent_type": "wait", "reason": "Hold reserve."})
    db = create_instance_from_template(template, "multiple-worker-roles", tmp_path)
    with closing(Platform(db)) as platform:
        report = run_simulation(platform, 1, providers={"agent_decision": repair_provider, "reserve_watch": watch_provider})
        assert report.decisions == 2
        assert "Keep the orbital laboratory stable." in repair_provider.prompts[0]
        assert "Monitor the reserve and conserve charge." in watch_provider.prompts[0]
        assert "Keep the backup reserve available." in watch_provider.prompts[0]
        assert repair_provider.tool_names == [["request_behavior", "wait"]]
        assert watch_provider.tool_names == [["wait"]]
        assert platform.store.repositories.entities.get_agent(repair["id"])["initial_state"]["active_bt_instance"]
        assert not platform.store.repositories.entities.get_agent(watch["id"])["initial_state"].get("active_bt_instance")


def test_world_pack_objective_changes_task_prompt_without_changing_permissions(tmp_path: Path):
    from sim2.world.agent_policies import objective_contract

    template = orbital_template()
    objective = {"objective": "Restore the orbital relay.", "completion_evidence": "A settled rise in reactor_stability."}
    template["prompts"] = {"agent": {"agent_prompt": {"objectives": {
        "tasks": {"agent_decision": {"agent_plan_selection": objective}},
    }}}}
    assert validate_world_template(template)["valid"]
    assert objective_contract(template["prompts"]["agent"], "narrative", "agent_plan_selection", profile="story")["objective"] != objective["objective"]
    package = write_world_package_from_template(template, tmp_path / "orbital-package")
    platform = Platform(create_instance(package, "orbital-instance", tmp_path / "runtime"))
    try:
        turn = AgentBridge(platform, OneChoiceProvider()).run(role="agent_decision", actor_id="unit_seven", task_type="agent_plan_selection")
        assert turn.result["status"] == "accepted"
        assert all(text in turn.prompt_history[0] for text in objective.values())
        assert turn.initial_context["task_objective"]["objective"] == objective["objective"]
    finally:
        platform.close()
    objective.pop("completion_evidence")
    errors = validate_world_template(template)["errors"]
    assert any("agent_prompt.objectives.tasks.agent_decision.agent_plan_selection" in error for error in errors)


def test_world_template_reports_cross_reference_errors_before_writing(tmp_path: Path):
    template = orbital_template()
    template["locations"][0]["routes"] = ["missing_module"]
    report = validate_world_template(template)
    assert report["valid"] is False
    assert any("missing_module" in item for item in report["errors"])
    try:
        write_world_package_from_template(template, tmp_path / "invalid")
    except ValueError as exc:
        assert "missing_module" in str(exc)
    else:  # pragma: no cover - protects the no-write invariant
        raise AssertionError("invalid world template was written")
    assert not (tmp_path / "invalid").exists()


def test_world_template_validates_generic_context_resolvers():
    template = orbital_template()
    template["rules"]["context_resolvers"] = {
        "cell_id": {"type": "first_inventory_item", "group": "power_cells"},
    }
    report = validate_world_template(template)
    assert report["valid"] is False
    assert any("unknown item group power_cells" in item for item in report["errors"])

    template["rules"]["item_groups"] = {"power_cells": ["charged_cell"]}
    assert validate_world_template(template) == {"valid": True, "errors": []}


def test_world_template_rejects_unexecutable_condition_and_misspelled_effect_fields():
    template = orbital_template()
    template["actions"][0]["preconditions"] = ["actor.location_id == 'reactor_bay'"]
    template["actions"][0]["effects"][0].pop("delta")
    template["actions"][0]["effects"][0]["amount"] = 0.1
    template["rules"]["minute_effects"][0]["effect"].pop("delta")
    template["rules"]["minute_effects"][0]["effect"]["amount"] = -0.01
    template["objects"][0].pop("type")
    errors = validate_world_template(template)["errors"]
    assert any("unsupported condition path: actor.location_id" in item for item in errors)
    assert sum("requires numeric delta" in item for item in errors) == 2
    assert any("fusion_core requires a non-empty type" in item for item in errors)


def test_world_template_validates_recipe_resource_scope():
    template = orbital_template()
    template["recipes"] = [{
        "id": "seal_patch",
        "name": "Seal patch",
        "inputs": [{"item": "polymer", "quantity": 1, "scope": "remote"}],
        "outputs": [{"item": "seal_patch", "quantity": 1}],
        "duration_minutes": 5,
    }]
    errors = validate_world_template(template)["errors"]
    assert any("polymer has unsupported scope remote" in item for item in errors)
    template["recipes"][0]["inputs"][0]["scope"] = "world"
    assert validate_world_template(template) == {"valid": True, "errors": []}


def test_world_template_validates_progression_contracts():
    template = orbital_template()
    template["rules"]["progression"] = [{
        "id": "stabilize_relay",
        "label": "Stabilize the relay",
        "audience": ["unit_seven"],
        "target_behaviors": ["stabilize_reactor"],
        "support_behaviors": [],
        "complete_when": {"event_type": "reactor.stabilized", "count": 1},
    }]
    assert validate_world_template(template) == {"valid": True, "errors": []}

    stage = template["rules"]["progression"][0]
    stage["audience"] = ["missing_unit"]
    stage["target_behaviors"] = ["missing_behavior"]
    stage["complete_when"] = {"event_type": "", "count": 0, "distinct_by": ["bad-key"]}
    errors = validate_world_template(template)["errors"]
    assert any("unknown audience member missing_unit" in item for item in errors)
    assert any("unknown behavior missing_behavior" in item for item in errors)
    assert any("event_type is required" in item for item in errors)
    assert any("count must be a positive integer" in item for item in errors)
    assert any("distinct_by must be a list" in item for item in errors)


def test_world_template_rejects_duplicate_action_information_and_behavior_outcome():
    template = orbital_template()
    template["actions"][0]["information"] = {
        "event_type": "reactor_stabilized",
        "summary": "The reactor reached a stable state.",
    }
    template["behavior_trees"][0]["outcome_events"] = [
        {"event_type": "reactor_stabilized", "summary": "The same result again."},
    ]
    errors = validate_world_template(template)["errors"]
    assert any("duplicates action information event reactor_stabilized" in item for item in errors)


def test_event_wake_groups_accept_a_behavior_outcome_without_a_local_wake(tmp_path: Path):
    template = orbital_template()
    template["behavior_trees"][0]["outcome_events"] = [
        {"event_type": "reactor_stabilized", "summary": "The reactor stabilized."},
    ]
    template["evolution"] = {
        "agent_roles": {"story": {"profile": "narrative", "objective": "Record verified reactor changes.", "tools": ["propose_story_beat", "wait"]}},
        "wakes": [
            {"id": "reactor_story", "on": "reactor_stabilized", "for": "story"},
        ],
    }
    package = write_world_package_from_template(template, tmp_path / "grouped-wake")
    assert describe_config(package)["valid"] is True


def test_world_template_rejects_duplicate_action_public_event_and_behavior_outcome():
    template = orbital_template()
    template["actions"][0]["effects"].append(
        {"type": "public_event", "event": "reactor_stabilized"},
    )
    template["behavior_trees"][0]["outcome_events"] = [
        {"event_type": "reactor_stabilized", "summary": "The reactor stabilized."},
    ]
    errors = validate_world_template(template)["errors"]
    assert any("duplicates action public_event reactor_stabilized" in item for item in errors)


def test_world_builder_agent_validates_exact_template_before_submission():
    provider = BuilderProvider(orbital_template())
    provider.max_agent_iterations = 3
    service = WorldBuilderService(provider)
    assert service.max_iterations == 3
    draft = service.build("Create an orbital relay during a radiation storm.")
    assert draft.template["world"]["id"] == "orbital_lab"
    assert draft.iterations == 2
    assert draft.usage == {"prompt_tokens": 200, "completion_tokens": 400, "cached_tokens": 0}
    assert provider.calls[0]["tools"]
    assert [item["function"]["name"] for item in provider.calls[0]["tools"]] == ["validate_world_template"]
    assert [item["function"]["name"] for item in provider.calls[1]["tools"]] == ["submit_world_template"]
    assert "opening behavior to the requested outcome" in provider.calls[0]["context"]
    second_messages = provider.calls[1]["messages"]
    assert any(message.get("role") == "tool" and "Template is valid" in message.get("content", "") for message in second_messages)


def test_world_builder_uses_its_own_provider_configuration(tmp_path, monkeypatch):
    from sim2.world_builder import load_authoring_router

    authoring_path = tmp_path / "authoring-llm.json"
    monkeypatch.setenv("SIM2_AUTHORING_LLM_CONFIG", str(authoring_path))
    with pytest.raises(FileNotFoundError, match="WorldBuilder model configuration"):
        load_authoring_router()
    authoring_path.write_text(json.dumps({
        "default_provider": "authoring",
        "providers": {"authoring": {"type": "openai_compatible", "base_url": "http://127.0.0.1:8192/v1", "model": "draft"}},
        "roles": {"world_builder": {"max_agent_iterations": 7}},
    }), encoding="utf-8")
    router = load_authoring_router()
    assert router.config.default_provider == "authoring"
    assert router.config.role_for("world_builder").max_agent_iterations == 7


def test_world_builder_runtime_smoke_rejects_structurally_valid_dead_start(monkeypatch):
    from sim2.platform.instances import service, smoke

    template = orbital_template()
    template["behavior_trees"][0]["entry_conditions"] = ["actor.state.charge < 0"]
    assert validate_world_template(template)["valid"] is True
    original_validations = []

    def count_raw_validations(candidate, **kwargs):
        if candidate is template:
            original_validations.append(candidate)
        return validate_world_template(candidate, **kwargs)

    monkeypatch.setattr(service, "validate_world_template", count_raw_validations)
    monkeypatch.setattr(smoke, "validate_world_template", count_raw_validations)
    errors = smoke_test_world_template(template)
    assert len(original_validations) == 1
    assert any("no executable initial behavior" in item for item in errors)
    assert any("actor.state.charge < 0" in item for item in errors)


def test_world_template_validates_action_catalog_resource_bindings():
    template = orbital_template()
    template["resources"] = [{
        "id": "coolant",
        "type": "resource",
        "name": "Coolant",
        "location_id": "reactor_bay",
        "initial_state": {"location_id": "reactor_bay", "quantity": 4},
    }]
    template["rules"]["item_labels"] = {"coolant": "Coolant"}
    template["rules"]["action_catalogs"] = {
        "gather": [{
            "id": "collect_coolant",
            "label": "Collect coolant",
            "location": "docking_ring",
            "resource_id": "coolant",
            "tier": "surface",
            "requires": ["actor.alive"],
            "effects": [{
                "type": "resource_withdrawal",
                "resource_id": "coolant",
                "amount": 1,
                "output_item": "coolant",
            }],
        }],
    }

    errors = validate_world_template(template)["errors"]

    assert any("collect_coolant" in error and "docking_ring" in error and "reactor_bay" in error for error in errors)
    template["rules"]["action_catalogs"]["gather"][0]["location"] = "reactor_bay"
    assert validate_world_template(template) == {"valid": True, "errors": []}


def test_pursuit_stage_checks_the_world_dsl_and_behavior_catalog():
    template = orbital_template()
    stage = {"title": "Inspect the relay", "text": "Follow up on the radiation storm.", "actions": ["stabilize_reactor"]}
    pursuit = {"label": "Repair the station", "stages": [dict(stage, when="world.solar_flux > 0.5"), stage]}
    template["world"].setdefault("ui", {})["pursuits"] = {"repair": pursuit}
    assert validate_world_template(template)["valid"]
    pursuit["stages"] = [dict(stage, when="world.missing_flux > 0", actions=["missing_behavior"], preview=123)]
    errors = validate_world_template(template)["errors"]
    assert any("fallback" in error for error in errors)
    assert any("stage needs known behaviors" in error for error in errors)
    assert any("stage preview must be text" in error for error in errors)
    assert any("undeclared world property missing_flux" in error for error in errors)


def test_gathering_and_shop_stations_validate_the_same_catalog_as_the_world():
    template = orbital_template()
    template["world"]["properties"].update(opens=100, closes=160, trades=0, last_sale=-1)
    ui = template["world"].setdefault("ui", {})
    stall = {"label": "Coolant", "offer": "1 crate", "ref": "stabilize_reactor", "source": "stabilize_reactor",
             "closed": "Stored", "want": "world.solar_flux > 0", "last_property": "last_sale"}
    ui["street_scene"] = {"places": {}, "gathering": {
        "location": "reactor_bay", "title": "Shift exchange", "receipts": ["delivery.done"],
        "start_property": "opens", "end_property": "closes", "count_property": "trades", "stalls": [stall],
    }}
    station = {"label": "Pump", "actions": ["stabilize_reactor"]}
    ui["holdings"] = {"plots": [{"id": "bay", "stations": [station]}]}
    assert validate_world_template(template)["valid"]
    stall["art_point"] = [20, 44]
    station["art_point"] = [70, 40]
    assert validate_world_template(template)["valid"]
    stall["art_point"] = [105, 44]
    station["art_point"] = [False, 40]
    station["actions"] = ["missing"]
    stall["want"] = "world.no_such_stock > 1"
    template["world"]["properties"]["closes"] = 80
    errors = validate_world_template(template)["errors"]
    assert any("opening hours" in row for row in errors)
    assert any("no_such_stock" in row for row in errors)
    assert any("stations need" in row for row in errors)
    assert sum("art_point" in row for row in errors) == 2


def test_location_worksite_can_render_an_orbital_station_and_validates_its_references():
    template = orbital_template()
    ui = template["world"].setdefault("ui", {})
    site = template["locations"][0]["id"]
    behavior = template["behavior_trees"][0]["id"]
    worksite = {
        "title": "反应堆面板", "art_point": [64, 30],
        "actions": [{"ref": behavior, "label": "调节反应堆", "repeat_label": "再次调节"}],
        "metrics": [{"label": "稳定度", "property": "reactor_stability", "unit": "percent"}],
    }
    ui["street_scene"] = {"places": {site: {"worksite": worksite}}}
    ui["palette"] = {"ink": "#172c29"}
    assert validate_world_template(template)["valid"]

    worksite["actions"][0]["ref"] = "missing_behavior"
    worksite["metrics"][0]["property"] = "missing_property"
    worksite["art_point"] = [101, 30]
    ui["palette"]["ink"] = "red"
    errors = validate_world_template(template)["errors"]
    assert all(any(key in message for message in errors) for key in (
        "worksite.actions", "worksite.metrics", "worksite.art_point", "world.ui.palette",
    ))


def test_portrait_settings_require_a_known_resident_slot_and_nonempty_style():
    template = orbital_template()
    ui = template["world"].setdefault("ui", {})
    actor = template["agents"][0]["id"]
    ui["portrait_slots"] = {actor: 35}
    ui["portrait_style"] = "Japanese animation with two cel shadows."
    assert validate_world_template(template)["valid"]
    for portraits in (["assets/cape.webp"], {"unknown": "assets/cape.webp"}):
        ui["portrait_art"] = portraits
        assert any("portrait_art" in msg for msg in validate_world_template(template)["errors"])
    ui.pop("portrait_art")
    ui["portrait_defaults"] = {actor: "assets/visitor.webp"}
    assert any("portrait_defaults" in msg for msg in validate_world_template(template)["errors"])
    ui.pop("portrait_defaults")
    for style in (False, "", "x" * 501):
        ui["portrait_style"] = style
        assert any("portrait_style" in msg for msg in validate_world_template(template)["errors"])
    ui.pop("portrait_style")
    for slots in ({actor: 36}, {actor: True}, {"unknown": 0}):
        ui["portrait_slots"] = slots
        assert any("portrait_slots" in msg for msg in validate_world_template(template)["errors"])


def test_build_with_instance_uses_the_new_package_when_world_ids_match(tmp_path):
    from contextlib import closing
    from sim2.api.authoring import AuthoringService

    service = AuthoringService(tmp_path, tmp_path / "runtime")
    template = orbital_template()
    assert service.build_world_package(template, output=".", overwrite=True)["status"] == "rejected"
    first = service.build_world_package(template, output="first")
    assert first["package_id"] == "orbital_lab"
    template["world"]["properties"]["reactor_stability"] = 0.73
    second = service.build_world_package(template, output="second", instance_id="edited")
    assert second["status"] == "passed", second
    assert second["package"]["path"] == str(tmp_path / "second")
    with closing(Platform(Path(second["db_path"]))) as platform:
        assert platform.store.repositories.metadata.world_properties()["reactor_stability"] == 0.73


def test_template_artwork_is_included_in_reimportable_export(tmp_path):
    import base64
    from sim2.api.authoring import AuthoringService

    name = "assets/cover.webp"
    data = (Path(__file__).parents[1] / "src/sim2/assets/portraits/portrait-00.webp").read_bytes()
    template = orbital_template()
    template["world"].update({"ui": {"cover_art": name}, "artwork": {name: base64.b64encode(data).decode("ascii")}})
    service = AuthoringService(tmp_path)
    exported = service.export(template)
    assert exported["status"] == "passed", exported
    draft = {"package_files": exported["files"], "artwork": exported["artwork"]}
    assert service.build_world_package(draft, output="roundtrip")["status"] == "passed"
    assert (tmp_path / "roundtrip" / name).read_bytes() == data


def test_current_instance_validation_and_description_use_its_source_directory(tmp_path):
    from contextlib import closing
    from sim2.api.service import ControlService

    package = write_world_package_from_template(orbital_template(), tmp_path / "original")
    db = create_instance(package, "current-world", tmp_path / "runtime")
    with closing(ControlService(db, authoring_root=tmp_path / "other")) as service:
        validated = service.authoring_validate()
        assert validated["status"] == "passed" and validated["manifest"]["world_id"] == "orbital_lab"
        described = service.authoring_describe()
        assert described["status"] == "passed" and described["source_path"] == str(package)
        assert service.authoring_validate({"path": str(package)})["status"] == "rejected"


def test_builder_checks_requested_change_and_accepts_only_current_validation_digest():
    from sim2.world_builder.service import TemplateValidation

    template = orbital_template()
    goal = {"property": "reactor_stability", "direction": "increase"}
    validation = TemplateValidation()
    proof = validation.validate(template, goal)
    assert proof["valid"], proof["errors"]
    assert validation.submit(None, proof["digest"])["status"] == "accepted"
    assert validation.submit(None, "previous")["status"] == "rejected"
    assert validation.submit({}, proof["digest"])["status"] == "rejected"
    stalled = orbital_template()
    for effect in stalled["actions"][0]["effects"]:
        if effect["type"] == "world_property_delta":
            effect["delta"] = 0
    failure = validation.validate(stalled)
    assert any("opening routine must increase reactor_stability" in err for err in failure["errors"])
    assert validation.submit(None, proof["digest"])["status"] == "rejected"


def test_builder_reports_nested_provider_cache_usage():
    class CachedBuilder(BuilderProvider):
        def complete_json(self, *, system, context, tools=None, messages=None):
            result = super().complete_json(system=system, context=context, tools=tools, messages=messages)
            result["_usage"]["prompt_tokens_details"] = {"cached_tokens": 60}
            return result

    draft = WorldBuilderService(CachedBuilder(orbital_template())).build("An orbital station.")
    assert draft.usage["cached_tokens"] == 120
    assert draft.usage["cache_measured_input_tokens"] == 200


def test_builder_repairs_a_draft_that_fails_the_choice_budget():
    import json

    from sim2.world_builder.playability import ChoiceBudget, ChoiceObservation, evaluate_choices

    sparse = orbital_template()
    repaired = orbital_template()
    repaired["world"]["properties"]["solar_flux"] = 1.0

    class RepairingBuilder(BuilderProvider):
        def complete_json(self, *, system, context, tools=None, messages=None):
            result = super().complete_json(system=system, context=context, tools=tools, messages=messages)
            attempt = len(self.calls)
            outcome = result["tool_calls"][0]["function"]
            if attempt == 2:
                assert "expected 3" in json.dumps(messages, ensure_ascii=False)
                outcome.update(name="validate_world_template", arguments=json.dumps({"template": repaired}))
            if attempt == 3:
                outcome["arguments"] = json.dumps({"template": repaired})
            return result

    def check(template):
        amount = template["world"]["properties"]["solar_flux"]
        outcomes = {"hold": 0, "route_power": 1, "use_reserve": 1 if amount < 1 else 2}
        return evaluate_choices([ChoiceObservation("power", 0, "supply", outcomes)],
                                ChoiceBudget(1, 3, 1, 10, ("supply",)), start=0, end=10, speed=1)

    draft = WorldBuilderService(RepairingBuilder(sparse), max_iterations=3).build(
        "Validate this station's choice of energy supply.", playability_check=check)
    assert draft.iterations == 3 and draft.template == repaired


def test_editor_repairs_duplicate_choices_using_real_platform_outcomes(tmp_path):
    from sim2.api.authoring import AuthoringService

    template = orbital_template()
    agent = template["agents"][0]
    for key, label in (("adjust_coil", "Adjust Coil"), ("charge_capacitor", "Charge Capacitor")):
        action = deepcopy(template["actions"][0])
        action["id"] = key
        template["actions"].append(action)
        behavior = deepcopy(template["behavior_trees"][0])
        behavior.update(id=key, agent_label=label, nodes=[{"type": "action", "action_id": key}])
        template["behavior_trees"].append(behavior)
        agent["initial_bt_ids"].append(key)
    revised = deepcopy(template)
    revised["actions"][1]["effects"] = [{"type": "world_property_delta", "property": "solar_flux", "delta": 0.1}]
    revised["actions"][2]["effects"] = [{"type": "attribute_delta", "attribute": "integrity", "delta": 5}]

    class FeedbackBuilder(BuilderProvider):
        def complete_json(self, *, system, context, tools=None, messages=None):
            response = super().complete_json(system=system, context=context, tools=tools, messages=messages)
            if len(self.calls) == 2:
                assert "1 distinct outcomes, expected 3" in json.dumps(messages)
                response["tool_calls"][0]["function"].update(
                    name="validate_world_template", arguments=json.dumps({"template": revised}),
                )
            elif len(self.calls) == 3:
                response["tool_calls"][0]["function"]["arguments"] = json.dumps({"template": revised})
            return response

    authoring = AuthoringService(authoring_root=tmp_path)
    result = authoring.build_from_brief("Give the relay crew three different opening actions.",
                                       provider=FeedbackBuilder(template))
    assert result["status"] == "passed", result
    assert result["template"] == revised
    assert result["audit"]["iterations"] == 3
    report = result["audit"]["playability"]
    assert report["passed"]
    assert report["widths"] == {3: 1}
    assert report["outcomes"]["Adjust Coil"]["world.solar_flux"] == pytest.approx(0.9)
    assert report["outcomes"]["Charge Capacitor"]["self.integrity"] == pytest.approx(87)


def test_project_form_and_compiler_share_structural_validation():
    from jsonschema import Draft202012Validator

    from sim2.platform.instances.service import world_template_schema
    from sim2.world.evolution.project import normalize_project_profile

    schema = world_template_schema()["properties"]["evolution"]["properties"]["agent_roles"]["additionalProperties"]["properties"]["planning"]
    validate = Draft202012Validator(schema).is_valid
    profile = {"scope": "world", "receipts": {"delivery.settled": ["units"]}}
    assert validate(profile) and normalize_project_profile(profile)["max_projects"] == 3
    for invalid in ({"receipts": {}}, {"review_delay": 2}, {"scope": "actor", "review_task": "review_delivery"}):
        invalid_profile = {**profile, **invalid}
        assert not validate(invalid_profile)
        with pytest.raises(ValueError, match="planning"):
            normalize_project_profile(invalid_profile)
    with pytest.raises(ValueError, match="urgent_within"):
        normalize_project_profile({**profile, "max_minutes": 5, "urgent_within": 6})
