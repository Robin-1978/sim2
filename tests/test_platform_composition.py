from __future__ import annotations

from dataclasses import fields
from graphlib import TopologicalSorter
from pathlib import Path

import pytest

from sim2.platform.instances.service import create_instance
from sim2.platform.runtime import Platform


WORLD = Path(__file__).parents[1] / "worlds" / "three_lanterns_town"


def test_platform_is_a_facade_over_explicit_services(tmp_path: Path) -> None:
    platform = Platform(create_instance(WORLD, "platform-composition", tmp_path / "runtime"))
    try:
        assert Platform.__bases__ == (object,)
        assert {item.name for item in fields(platform._services)} >= {
            "api",
            "intent",
            "execution",
            "tick",
            "evolution",
            "activity",
            "definitions",
            "entities",
            "story",
            "world_changes",
        }
        assert platform.status()["world_minute"] == 0
        assert platform.tick_snapshot()["world_minute"] == 0
        assert platform.submit_behavior.__self__ is platform._services.intent
    finally:
        platform.close()


def test_new_behavior_assignment_returns_as_actor_work(tmp_path: Path) -> None:
    platform = Platform(create_instance(WORLD, "behavior-assignment-feedback", tmp_path / "runtime"))
    try:
        result = platform.submit_definition_proposal(
            "god",
            {
                "definition_type": "action",
                "name": "Record Assignment Result",
                "definition": {
                    "duration": {"minutes": 1},
                    "effects": [{"type": "world_property_delta", "property": "fog_pressure", "delta": 0.01}],
                    "success": {"result": "assignment recorded"},
                    "failure": {"result": "assignment failed"},
                },
                "followup_behavior": {
                    "name": "Record Assigned Work",
                    "assign_to": ["梅岚"],
                    "definition": {
                        "goal": "Record the verified assignment result before the next review.",
                        "nodes": [{"type": "action", "action_id": "Record Assignment Result"}],
                        "success_results": ["assignment recorded"],
                        "failure_results": ["assignment failed"],
                    },
                },
            },
        )
        assert result["status"] == "accepted", result
        agent = platform.store.repositories.entities.get_agent("mei_lan")
        assignments = [item for item in agent.get("behavior_assignments", []) if item.get("status") == "assigned"]
        assert assignments and assignments[-1]["goal"] == "Record the verified assignment result before the next review."
        tasks = [
            item for item in platform.ready_evolution_tasks()
            if item.get("actor_id") == "mei_lan" and str(item.get("task_type", "")).startswith("behavior_assigned:")
        ]
        assert tasks
        view = platform.decision_view("mei_lan")
        assert any("Record the verified assignment result" in str(item) for item in view.get("behavior_assignments", []))
    finally:
        platform.close()


def test_services_expose_only_declared_dependencies(tmp_path: Path) -> None:
    platform = Platform(create_instance(WORLD, "explicit-service-dependencies", tmp_path / "runtime"))
    try:
        events = platform._services.events
        assert events.store is platform.store
        assert {item.name for item in fields(events)} == {"store", "uow", "projects", "wakes"}
        owners = {id(getattr(platform._services, item.name)): item.name for item in fields(platform._services)}
        graph = {}
        for owner in fields(platform._services):
            service = getattr(platform._services, owner.name)
            graph[owner.name] = {
                owners[id(value)]
                for dependency in fields(service)
                if id(value := getattr(service, dependency.name)) in owners
            }
        assert len(tuple(TopologicalSorter(graph).static_order())) == len(owners)
        with pytest.raises(AttributeError):
            _ = events.submit_behavior
        with pytest.raises(AttributeError):
            _ = events.missing_dependency
    finally:
        platform.close()


def test_attribute_configuration_is_published_after_commit(tmp_path: Path) -> None:
    platform = Platform(create_instance(WORLD, "attribute-commit", tmp_path))
    proposal = {
        "definition_type": "attribute",
        "name": "Resolve",
        "definition": {"kind": "state", "min": 0, "max": 100, "default": 50, "cost_mode": "decrease", "prompt": "Higher means more resolve."},
        "evidence": "Repeated defense reports show a missing readiness measure.",
    }
    try:
        schema = platform.attribute_schema
        with pytest.raises(RuntimeError, match="rollback"):
            with platform.store.transaction():
                assert platform.submit_definition_proposal("god", proposal)["status"] == "accepted"
                assert platform.attribute_schema is schema
                raise RuntimeError("rollback")
        assert platform.attribute_schema is schema
        assert platform.submit_definition_proposal("god", proposal)["status"] == "accepted"
        assert "resolve" in platform.attribute_schema.by_id
        assert platform._services.activity.rules.attribute_schema is platform.attribute_schema
    finally:
        platform.close()


def test_source_directory_handles_legacy_bootstrap_reports(tmp_path: Path) -> None:
    platform = Platform(create_instance(WORLD, "bootstrap-source", tmp_path))
    try:
        assert Path(platform.source_directory()) == WORLD
        for report in (None, "text", {}, {"config_dir": ""}, {"config_dir": 1}):
            with platform.store.transaction():
                platform.store.repositories.metadata.set("bootstrap_report", report)
            assert platform.source_directory() is None
    finally:
        platform.close()
