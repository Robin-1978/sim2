"""Registered role identity survives proposal admission, audit and dispatch."""

from __future__ import annotations

from collections.abc import Callable
import json
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from shutil import copytree
from typing import Any

import pytest
import yaml

from sim2.bridge.agent import AgentBridge
from sim2.platform.instances.service import create_instance
from sim2.platform.runtime import Platform
from sim2.world.evolution.agent_roles import workflow_instance
from sim2.world.evolution.config import normalize_evolution_config
from sim2.world.intents.models import BehaviorIntent

WORLD = Path(__file__).resolve().parents[1] / "worlds" / "starter_village"


@pytest.fixture
def platform(tmp_path: Path):
    instance = Platform(create_instance(WORLD, "role-identity", tmp_path / "runtime"))
    declaration = {"profile": "structure", "tools": ["propose_world_change", "wait"]}
    config = normalize_evolution_config({"agent_roles": {
        "north_builder": {**declaration, "default": True, "objective": "Build in the north."},
        "south_builder": {**declaration, "objective": "Build in the south."},
    }})
    with instance.store.transaction():
        instance.store.repositories.metadata.set("evolution", config)
    assert workflow_instance(instance.store.repositories.metadata.get("evolution"), "structure") == "north_builder"
    try:
        yield instance
    finally:
        instance.close()


def rule_change(
    rule_id: str, wake: list[str], *, condition: str = "event.recent.clinic.fever_reported == true",
    effect: str = "clinic.triage_alert", behaviors: tuple[str, ...] = ("Heal Target",),
) -> dict[str, Any]:
    return {"change_type": "rule", "summary": "Review the clinic event.", "rule": {
        "id": rule_id, "condition": condition, "effect": effect,
        "behavior_names": list(behaviors), "wake": wake,
    }}


def outcome(result: dict[str, Any]) -> str:
    return result.get("failed_check") or result["status"]


def submit_model(platform: Platform, registered: str, change: dict[str, Any], *, native: bool) -> dict:
    class Provider:
        def complete_json(self, *, tools=None, **kwargs):
            assert any(tool["function"]["name"] == "propose_world_change" for tool in tools)
            if native:
                return {"tool_calls": [{"id": "rule-submission", "type": "function", "function": {
                    "name": "propose_world_change", "arguments": json.dumps(change),
                }}]}
            return {"intent_type": "propose_world_change", **change}

    turn = AgentBridge(platform, Provider(), max_iterations=1).run(role=registered, actor_id=registered)
    if turn.result.get("status") == "accepted":
        receipt, = platform.store.repositories.events.events_by_ids([turn.result["event_id"]])
        call = platform.store.connection.execute(
            "SELECT role,actor_id FROM llm_call WHERE call_id=?", (receipt["model_call_id"],),
        ).fetchone()
        assert (receipt["role_id"], call["role"], call["actor_id"]) == (registered, registered, registered)
    return turn.result if turn.result.get("status") == "accepted" else turn.transcript[-1]["result"]


def submit_native(platform: Platform, registered: str, change: dict[str, Any]) -> str:
    return outcome(submit_model(platform, registered, change, native=True))


def submit_json(platform: Platform, registered: str, change: dict[str, Any]) -> str:
    return outcome(submit_model(platform, registered, change, native=False))


def submit_direct(platform: Platform, registered: str, change: dict[str, Any]) -> str:
    return outcome(platform.submit_world_change(registered, change, origin_role=registered))


SUBMITTERS: dict[str, Callable[[Platform, str, dict[str, Any]], str]] = {
    "native": submit_native, "json": submit_json, "direct": submit_direct,
}
SCENARIOS = {
    "self": ("north_builder", ["north_builder"], "rule_self_wake"),
    "peer": ("north_builder", ["south_builder"], "accepted"),
    "alias_to_self": ("north_builder", ["structure"], "rule_self_wake"),
    "alias_to_peer": ("south_builder", ["structure"], "accepted"),
}
CASES = [
    pytest.param(path, name, id=f"{path}-{name}")
    for path in SUBMITTERS for name in SCENARIOS
]


@pytest.mark.parametrize(("path", "name"), CASES)
def test_wake_check_uses_the_registered_role(platform: Platform, path: str, name: str) -> None:
    registered, wake, expected = SCENARIOS[name]

    assert SUBMITTERS[path](platform, registered, rule_change("r1", wake)) == expected
    assert any(rule["id"] == "r1" for rule in platform.rule_compiler.all_rules()) == (expected == "accepted")
    platform.inject_event("clinic.fever_reported", {})
    platform.step()
    tasks = [(task["role"], task["actor_id"]) for task in platform.ready_evolution_tasks() if task["task_type"] == "rule:r1"]
    target = "north_builder" if wake == ["structure"] else wake[0]
    assert tasks == ([(target, target)] if expected == "accepted" else [])


def chained_rules(platform: Platform, wake: list[str]) -> tuple[str, str]:
    first = submit_direct(platform, "south_builder", rule_change("ra", ["north_builder"]))
    chained = submit_direct(platform, "south_builder", rule_change(
        "rb", wake, condition="event.recent.world.rule.ra == true", effect="policy.chain", behaviors=(),
    ))
    return first, chained


def test_signal_cycle_is_detected_for_the_registered_role_id(platform: Platform) -> None:
    assert chained_rules(platform, ["north_builder"]) == ("accepted", "rule_signal_cycle")


def test_signal_cycle_is_detected_through_a_capability_alias(platform: Platform) -> None:
    assert chained_rules(platform, ["structure"]) == ("accepted", "rule_signal_cycle")


def test_unresolvable_wake_target_is_rejected(platform: Platform) -> None:
    result = platform.submit_world_change("north_builder", rule_change("ghost", ["no_such_role"]), origin_role="north_builder")

    assert result["status"] == "rejected"
    assert result["failed_check"] == "rule_wake_target"


def test_several_roles_for_one_capability_need_an_explicit_default() -> None:
    declaration = {"profile": "structure", "tools": ["propose_world_change", "wait"], "objective": "Build."}

    with pytest.raises(ValueError, match="profile structure requires exactly one default role"):
        normalize_evolution_config({"agent_roles": {"zulu_builder": declaration, "alpha_builder": declaration}})


def test_explicit_default_survives_compilation_and_reopen(tmp_path: Path) -> None:
    declaration = {"profile": "structure", "tools": ["wait"], "objective": "Build."}
    package = tmp_path / "explicit-default"
    copytree(WORLD, package)
    (package / "prompts" / "agent.yaml").write_text("agent_prompt: {}\n", encoding="utf-8")
    (package / "evolution.yaml").write_text(yaml.safe_dump({
        "agent_roles": {"alpha_builder": declaration, "zulu_builder": {**declaration, "default": True}},
        "wakes": [{"id": "report", "for": "structure", "on": "clinic.fever_reported"}],
    }), encoding="utf-8")
    db = create_instance(package, "default-role", tmp_path / "runtime")
    for _ in range(2):
        with closing(Platform(db)) as world:
            assert list(world.evolution_config()["event_wake_policy"]["consumers"]) == ["zulu_builder"]
            assert workflow_instance(world.evolution_config(), "structure") == "zulu_builder"


def test_direct_paths_infer_author_and_reject_a_mismatched_author(platform: Platform) -> None:
    change = rule_change("wrong-author", ["north_builder"])
    assert outcome(platform.submit_world_change("north_builder", change)) == "rule_self_wake"
    assert outcome(platform.submit_world_change("north_builder", change, origin_role="south_builder")) == "world_change_origin"


def test_inferred_role_still_requires_the_task_tool_grant(platform: Platform) -> None:
    with platform.store.transaction():
        evolution = platform.evolution_config()
        evolution["agent_roles"]["north_builder"]["task_tools"] = {"observe": ["wait"]}
        platform.store.repositories.metadata.set("evolution", evolution)

    change = rule_change("ungranted", ["south_builder"])
    assert outcome(platform.submit_world_change("north_builder", change, task_type="observe")) == "world_change_origin"
    assert all(rule["id"] != "ungranted" for rule in platform.rule_compiler.all_rules())


@pytest.mark.parametrize("consumer", ["lin_bo", "林泊"])
def test_rule_dispatch_uses_the_resident_turn_binding_for_either_spelling(platform: Platform, consumer: str) -> None:
    repo = platform.store.repositories
    with platform.store.transaction():
        evolution = deepcopy(repo.metadata.get("evolution"))
        evolution["agent_roles"]["watch_turn"] = {"profile": "decision", "objective": "Act on local facts.", "tools": ["wait"]}
        repo.metadata.set("evolution", evolution)
        resident = repo.entities.get_agent("lin_bo")
        resident["agent_roles"] = {"resident_turn": "watch_turn"}
        repo.entities.update_agent("lin_bo", resident)
    change = rule_change("resident-turn", [consumer])
    assert outcome(platform.submit_world_change("north_builder", change)) == "accepted"
    platform.inject_event("clinic.fever_reported", {})
    platform.step()
    assert [(task["role"], task["actor_id"]) for task in platform.ready_evolution_tasks()
            if task["task_type"] == "rule:resident-turn"] == [("watch_turn", "lin_bo")]


def test_rule_keeps_its_author_when_an_alias_is_rebound(platform: Platform) -> None:
    assert outcome(platform.submit_world_change("south_builder", rule_change("rebound", ["structure"]))) == "accepted"
    with platform.store.transaction():
        evolution = platform.evolution_config()
        evolution["agent_roles"]["north_builder"].pop("default")
        evolution["agent_roles"]["south_builder"]["default"] = True
        platform.store.repositories.metadata.set("evolution", evolution)

    platform.inject_event("clinic.fever_reported", {})
    platform.step()
    assert not any(task["task_type"] == "rule:rebound" for task in platform.ready_evolution_tasks())


def test_event_wake_uses_the_declared_role_scope(platform: Platform) -> None:
    role = "agent_reflection"
    config = normalize_evolution_config({
        "agent_roles": {role: {"profile": "narrative", "objective": "Record public events.", "tools": ["wait"]}},
        "wakes": [{"on": "clinic.fever_reported", "for": role}],
    })
    with platform.store.transaction():
        platform.store.repositories.metadata.set("evolution", config)
        receipt = platform._services["events"].publish("clinic.fever_reported", None, 0, wake="configured")

    task = platform.store.repositories.evolution.get_task(f"{role}:event:{receipt}")
    assert (task["role"], task["actor_id"], task["source_event_id"]) == (role, role, receipt)


def test_definition_contract_and_receipts_use_the_configured_narrator(platform: Platform) -> None:
    with platform.store.transaction():
        evolution = platform.evolution_config()
        evolution["agent_roles"]["clinic_chronicler"] = {"profile": "narrative", "objective": "Keep clinic records.", "tools": ["wait"]}
        platform.store.repositories.metadata.set("evolution", evolution)
    event = {"event_type": "clinic.review_completed", "summary": "The clinic completed a review.", "wake": ["south_builder"]}
    proposal = {
        "definition_type": "action", "name": "Record Clinic Review",
        "definition": {
            "duration": {"minutes": 1}, "preconditions": ["actor.alive"],
            "success": {"condition": "actor.alive", "result": "review_recorded"},
            "failure": {"condition": "actor.incapacitated", "result": "review_failed"},
            "effects": [{"type": "attribute_delta", "attribute": "reputation", "delta": 1}],
            "information": {"event_type": "clinic.review_logged", "wake": ["clinic_chronicler"]},
        },
        "followup_behavior": {
            "name": "Review Clinic Ledger", "assign_to": ["林泊"],
            "definition": {
                "summary": "Log a clinic review.", "entry_conditions": ["actor.alive"],
                "actions": ["Record Clinic Review"], "success_results": ["review_recorded"],
                "failure_results": ["review_failed"], "outcome_events": [event],
            },
        },
    }
    required = {"require_story_outcome": True}
    rejected = platform.submit_definition_proposal("north_builder", proposal, contract=required)
    assert outcome(rejected) == "evolution_contract" and rejected["narrative_role"] == "clinic_chronicler"
    event["wake"] = ["clinic_chronicler"]
    submitted = platform.submit_definition_proposal("north_builder", proposal, contract=required)
    assert submitted["status"] == "accepted", submitted
    started = platform.submit_behavior(BehaviorIntent(
        "lin_bo", f"behavior:{submitted['bound_behavior_id']}", {}, {}, "Review the ledger.", 1, "clinic-review",
    ))
    assert started["status"] == "accepted", started
    platform.step()
    events = platform.store.repositories.events.recent_events_by_types(["clinic.review_completed", "clinic.review_logged"])
    assert {event["event_type"] for event in events if event["story_source"]} == {"clinic.review_completed", "clinic.review_logged"}
    sources = {task["source_event_id"] for task in platform.ready_evolution_tasks() if task["role"] == "clinic_chronicler"}
    assert sources == {event["event_id"] for event in events}
