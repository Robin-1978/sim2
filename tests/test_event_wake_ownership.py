from __future__ import annotations

from pathlib import Path

import pytest

from agent_role_fixtures import agent_roles

from sim2.platform.instances.service import create_instance
from sim2.platform.runtime import Platform


WORLD = Path(__file__).parents[1] / "worlds" / "three_lanterns_town"


def test_runtime_events_have_one_platform_owner(tmp_path: Path) -> None:
    platform = Platform(create_instance(WORLD, "event-owner", tmp_path / "runtime"))
    try:
        service = platform._services["events"]
        assert platform._service_context.services["events"] is service
        assert service.append.__self__ is service
        assert service.queue_consumer.__self__ is service
        event_id = service.append("audit.fact", "luo_shan", 3, {"summary": "A fact was committed."})
        event = platform.store.repositories.events.events_by_ids([event_id])[0]
        assert event["world_instance_id"] == "event-owner"
        assert event["world_revision"] == int(platform.store.repositories.metadata.get("world_revision", 0) or 0)
    finally:
        platform.close()


@pytest.mark.parametrize(("batch", "distinct"), [(True, False), (False, True), (False, False)])
def test_actor_scoped_wakes_keep_evidence_per_resident(tmp_path: Path, batch: bool, distinct: bool) -> None:
    platform = Platform(create_instance(WORLD, "wake-scope", tmp_path))
    try:
        store = platform.store
        policy = {"actor_scoped": True}
        if batch:
            policy["batch_minutes"] = 10
        else:
            policy["event_groups"] = [{
                "id": "resident_work", "event_types": ["review.work"], "minimum_events": 2,
                **({"distinct_by": ["stage"]} if distinct else {}),
            }]
        with store.transaction():
            store.repositories.metadata.set("evolution", {"agent_roles": agent_roles("agent_reflection"), "event_wake_policy": {"consumers": {"agent_reflection": policy}}})
            events = platform._services["events"]
            for stage in ("first", "second"):
                for actor in ("luo_shan", "mei_lan"):
                    events.publish("review.work", actor, 0, {"stage": stage}, wake="configured")
        tasks = store.repositories.evolution.ready_evolution_tasks()
        assert {task["actor_id"] for task in tasks} == {"luo_shan", "mei_lan"}
        for task in tasks:
            assert [event["actor_id"] for event in task["source_events"]] == [task["actor_id"]] * 2
    finally:
        platform.close()


def test_minute_zero_wake_respects_configured_cooldown(tmp_path: Path) -> None:
    platform = Platform(create_instance(WORLD, "wake-cooldown", tmp_path))
    try:
        store = platform.store
        with store.transaction():
            store.repositories.metadata.set("evolution", {"agent_roles": agent_roles("story"), "event_wake_policy": {"consumers": {"story": {
                "event_groups": [{"id": "review", "event_types": ["review.work"], "cooldown_minutes": 60}],
            }}}})
            events = platform._services["events"]
            for minute in (0, 1, 60):
                events.publish("review.work", "luo_shan", minute, {}, wake="configured")
        tasks = store.repositories.evolution.ready_evolution_tasks()
        assert [task["due_minute"] for task in tasks] == [0, 60]
    finally:
        platform.close()


def test_event_service_preserves_explicit_causal_metadata(tmp_path: Path) -> None:
    platform = Platform(create_instance(WORLD, "event-causality", tmp_path / "runtime"))
    try:
        event_id = platform._services["events"].append(
            "audit.followup",
            "mei_lan",
            7,
            {"summary": "A follow-up was committed."},
            causation_id="intent-7",
            correlation_id="activity-7",
        )
        event = platform.store.repositories.events.events_by_ids([event_id])[0]
        assert event["causation_id"] == "intent-7"
        assert event["correlation_id"] == "activity-7"
    finally:
        platform.close()


def test_information_observation_does_not_become_recovery_without_explicit_flag(tmp_path: Path) -> None:
    platform = Platform(create_instance(WORLD, "observation-is-not-recovery", tmp_path / "runtime"))
    try:
        agent = platform.store.repositories.entities.get_agent("luo_shan")
        action = {
            "id": "inspect_without_recovery_flag",
            "information": {
                "event_type": "observation.object_inspected",
                "summary": "The object was inspected.",
                "fact": "The object is present.",
                "result": "object_inspected",
            },
        }
        with platform.store.transaction():
            platform._services["activity"]._record_information_result(
                agent,
                action,
                {"object_id": "caravan_ledger"},
                0,
            )
        event_types = [item["event_type"] for item in platform.store.repositories.events.recent_events(limit=10)]
        assert "observation.object_inspected" in event_types
        assert "object.recovered" not in event_types
    finally:
        platform.close()


def test_wake_rejects_an_unpersisted_or_mismatched_source_event(tmp_path: Path) -> None:
    platform = Platform(create_instance(WORLD, "wake-source-validation", tmp_path / "runtime"))
    try:
        with pytest.raises(ValueError, match="unknown event"):
            platform._services["events"].queue_consumer(
                "story", 999999, "audit.fact", "luo_shan", 0,
            )
        event_id = platform._services["events"].append("audit.fact", "luo_shan", 0, {})
        with pytest.raises(ValueError, match="type mismatch"):
            platform._services["events"].queue_consumer(
                "story", event_id, "audit.other", "luo_shan", 0,
            )
    finally:
        platform.close()

