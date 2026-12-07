from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from agent_role_fixtures import agent_roles

from sim2.platform.instances.service import create_instance, validate_config
from sim2.world.evolution.config import normalize_evolution_config
from sim2.infra.storage.store import WorldStore


def test_compact_evolution_compiles_to_runtime_policy() -> None:
    roles = agent_roles("agent_reflection", "god", "story")
    roles["god"]["task_runtime"] = {"review_supplies": {"every": "1w"}}
    compiled = normalize_evolution_config({
        "agent_roles": roles,
        "cadence": {"reflection": "1d"},
        "wakes": [
            {
                "on": "cistern.reviewed",
                "for": "god",
                "count": 3,
                "every": "1w",
                "tools": ["propose_institution", "wait"],
                "definition_type": "institution",
                "purpose": "Decide whether the repeated review needs a public institution.",
            },
            {"on": "institution.activated", "for": "story"},
        ],
    })

    assert compiled["schedule"] == {"agent_reflection_minutes": 1440}
    assert compiled["agent_roles"]["god"]["task_runtime"]["review_supplies"]["every"] == 10080
    god = compiled["event_wake_policy"]["consumers"]["god"]
    group = god["event_groups"][0]
    assert group["event_types"] == ["cistern.reviewed"]
    assert group["minimum_events"] == 3
    assert group["cooldown_minutes"] == 10080
    assert group["agent_contract"]["evidence_sources"] == [{"event_types": ["cistern.reviewed"]}]
    assert group["agent_contract"]["required_definition_type"] == "institution"
    assert compiled["event_wake_policy"]["consumers"]["story"]["direct_event_types"] == ["institution.activated"]


def test_compact_evolution_rejects_ambiguous_fields_and_durations() -> None:
    with pytest.raises(ValueError, match="retired fields"):
        normalize_evolution_config({"schedule": {"god_local_minutes": 10}})
    roles = agent_roles("god")
    roles["god"]["task_runtime"]["review_supplies"] = {"every": "soon"}
    with pytest.raises(ValueError, match="invalid duration"):
        normalize_evolution_config({"agent_roles": roles})
    with pytest.raises(ValueError, match="unknown field"):
        normalize_evolution_config({"wakes": [{"on": "x", "for": "god", "threshold": 3}]})
    with pytest.raises(ValueError, match="unknown field"):
        normalize_evolution_config({"wakes": [{"on": "x", "for": "god", "evidence": [{"event_types": ["x"]}]}]})


def test_compact_evolution_is_valid_and_stored_compiled(tmp_path: Path) -> None:
    source = Path(__file__).parents[1] / "worlds" / "three_lanterns_town"
    package = tmp_path / "compact-town"
    package.mkdir()
    for path in source.iterdir():
        if path.name == "__pycache__":
            continue
        target = package / path.name
        if path.is_file():
            target.write_bytes(path.read_bytes())
    roles = agent_roles("agent_reflection", "god", "story")
    roles["god"]["task_runtime"] = {"review_supplies": {"every": "1w"}}
    (package / "evolution.yaml").write_text(yaml.safe_dump({
        "agent_roles": roles,
        "cadence": {"reflection": "1d"},
        "wakes": [
            {"on": "cistern.reviewed", "for": "god", "count": 3, "tools": ["propose_institution", "wait"], "external": True},
            {"on": "institution.activated", "for": "story"},
            {"on": "cistern.reviewed", "for": "story"},
            {"on": "research.completed", "for": "god", "count": 2, "every": "1w"},
            {"on": "world.location.created", "for": "god", "tools": ["propose_entity", "wait"]},
            {"on": "civilization.milestone", "for": "god"},
        ],
    }, allow_unicode=True, sort_keys=False), encoding="utf-8")

    report = validate_config(package)
    assert report["valid"] is True, report["errors"]
    db_path = create_instance(package, "compact-town", tmp_path / "runtime")
    store = WorldStore(db_path)
    try:
        evolution = store.repositories.metadata.get("evolution")
        assert "wakes" not in evolution
        tasks = store.repositories.evolution.due_evolution_tasks(10080)
        assert [(task["task_id"], task["due_minute"]) for task in tasks if task["role"] == "god"] == [
            ("cadence:god:review_supplies", 10080),
        ]
        del evolution["agent_roles"]["god"]["task_runtime"]["review_supplies"]
        evolution["agent_roles"]["story"]["task_runtime"] = {"write_digest": {"every": 30}}
        with store.transaction():
            store.repositories.metadata.set("evolution", evolution)
            store.repositories.evolution.sync_world_cadence(evolution, 5)
        assert store.repositories.evolution.get_task("cadence:god:review_supplies")["status"] == "cancelled"
        assert [(task["task_id"], task["due_minute"]) for task in store.repositories.evolution.due_evolution_tasks(35)] == [
            ("cadence:story:write_digest", 35),
        ]
        assert evolution["event_wake_policy"]["consumers"]["god"]["event_groups"]
    finally:
        store.close()


@pytest.mark.parametrize("change", ["unknown_profile", "wrong_keys", "unknown_field", "missing_contract", "past_deadline"])
def test_growth_evidence_and_its_review_are_validated_before_boot(change: str) -> None:
    director = {"targets": ["social"], "window": "3d", "evidence": {"social": "social_activity"}}
    if change == "unknown_profile":
        director["evidence"]["social"] = "missing"
    elif change in {"wrong_keys", "unknown_field"}:
        uses = {"event": "record.used", "key": ["owner", "name"] if change == "wrong_keys" else ["name"]}
        if change == "unknown_field":
            uses["when"] = "world.ready"
        director["evidence"]["social"] = [{"registered": [{"event": "record.created", "key": ["name"]}], "used": [uses]}]
    else:
        director["followups"] = {"social": {"after": "3d" if change == "past_deadline" else "1m",
                                             "for": "story", "task": "review"}}
    with pytest.raises(ValueError):
        normalize_evolution_config({"director": director})

def test_director_world_instructions_belong_to_the_role_protocol():
    with pytest.raises(ValueError, match=r"agent_prompt.protocol.director"):
        normalize_evolution_config({"director": {"instruction": "Select a direction."}})


def test_world_template_rejects_misspelled_role_and_scalar_protocol():
    from sim2.platform.instances.service import validate_world_template, world_package_template

    template = world_package_template(Path(__file__).parents[1] / "worlds" / "gate_town", include_artwork=False)
    protocols = template["prompts"]["agent"]["agent_prompt"]["protocol"]
    protocols["dicector"] = protocols["director"]
    protocols["director"] = "choose"
    errors = validate_world_template(template)["errors"]
    assert "unknown agent_prompt.protocol role: dicector" in errors
    assert "agent_prompt.protocol.director must be a list of nonempty instructions" in errors


def test_authored_conversation_validates_matching_and_trade_terms():
    from sim2.platform.instances.service import validate_world_template, world_package_template

    template = world_package_template(Path(__file__).parents[1] / "worlds" / "gate_town", include_artwork=False)
    topics = template["rules"]["resident_conversations"]["residents"]["pump_sutao"]["topics"]
    topics["spare_water"]["phrases"] = [""]
    topics["spare_water"]["lines"][0]["offer"]["want"]["coin"] = -5
    errors = validate_world_template(template)["errors"]
    assert any("spare_water.phrases" in error for error in errors)
    assert any("spare_water.offer" in error for error in errors)
