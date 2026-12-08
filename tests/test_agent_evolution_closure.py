"""Regression coverage for the Decision, Director, God and Story hand-offs."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from agent_role_fixtures import DirectorChoice

from sim2.bridge.simulation.runner import run_simulation
from sim2.bridge.agent import AgentBridge
from sim2.platform.instances.service import create_instance
from sim2.world.evolution.config import normalize_evolution_config
from sim2.world.intents.models import BehaviorIntent
from sim2.platform.runtime import Platform

WORLDS = Path(__file__).parents[1] / "worlds"


class Wait:
    def complete_json(self, **kwargs):
        return {"intent_type": "wait", "reason": "Await new evidence."}


@pytest.fixture
def open_world(tmp_path):
    worlds = []

    def open_instance(name="three_lanterns_town"):
        path = create_instance(WORLDS / name, f"closure-{len(worlds)}", tmp_path)
        platform = Platform(path)
        worlds.append(platform)
        return platform

    yield open_instance
    for platform in worlds:
        platform.close()


def configure(platform, **settings):
    repo = platform.store.repositories.metadata
    with platform.store.transaction():
        roles = repo.get("evolution")["agent_roles"]
        repo.set("evolution", normalize_evolution_config({"agent_roles": roles, **settings}))


def emit(platform, event_type, actor="luo_shan", *, publish=False, **payload):
    with platform.store.transaction():
        events = platform._services["events"]
        minute = platform.store.repositories.metadata.world_minute()
        if publish:
            return events.publish(event_type, actor, minute, payload, wake="configured")
        return events.append(event_type, actor, minute, payload)


def task_rows(platform, task_type):
    return list(platform.store.connection.execute(
        "SELECT task_id, status, actor_id, data_json FROM evolution_task WHERE task_type=? ORDER BY rowid",
        (task_type,),
    ))


def chapter(summary, **fields):
    return {"beat": summary, "summary": summary, "audience": ["罗杉"], **fields}


def test_director_replacement_dispatches_even_with_old_ready_task(open_world):
    platform = open_world()
    configure(platform, director={"cadence": 1, "window": 1, "targets": ["place"]})
    run_simulation(platform, 2, providers={"director": DirectorChoice("place")})
    plan = platform.store.repositories.metadata.get("season_plan")
    tasks = platform.ready_evolution_tasks()
    structural = [task for task in tasks if task["task_type"] == "god_structural"]
    assert plan["created_minute"] == 2
    assert any(task["season_plan"]["plan_id"] == plan["plan_id"] for task in structural)
    assert len(task_rows(platform, "god_structural")) == 2
    assert [row["status"] for row in task_rows(platform, "god_structural")] == ["completed", "ready"]


def test_active_plan_recovers_missing_buildout_task(open_world):
    platform = open_world()
    configure(platform, director={"cadence": 1, "window": 10, "targets": ["place"]})
    run_simulation(platform, 1, providers={"director": DirectorChoice("place")})
    original = platform.store.repositories.metadata.get("season_plan")
    with platform.store.transaction():
        platform.store.connection.execute("DELETE FROM evolution_task WHERE task_type='god_structural'")
    platform.step()
    (task,) = [task for task in platform.ready_evolution_tasks() if task["task_type"] == "god_structural"]
    assert task["season_plan"]["plan_id"] == original["plan_id"]


def test_triggered_god_keeps_contract_and_remains_pending_after_wait(open_world):
    platform = open_world()
    configure(
        platform,
        contracts={"god_structural": {"tools": ["wait"], "required_content": {"entities": ["Absent Dock"]}}},
        triggers=[{"id": "build_dock", "when": "true", "invoke": ["god_structural"]}],
    )
    turns = []
    run_simulation(platform, 1, providers={"god": Wait()}, turn_observer=lambda turn, actor: turns.append(turn))
    (turn,) = turns
    assert turn.task_type == "god_structural"
    assert turn.result["task_status"] == "incomplete"
    assert "Absent Dock" in "\n".join(turn.prompt_history)
    assert task_rows(platform, "god_structural")[0]["status"] == "scheduled"


def test_independent_structural_tasks_use_distinct_checkpoints(open_world):
    platform = open_world("dynamic_social_probe")
    configure(platform, contracts={"god_structural": {
        "tools": ["propose_entity"], "stages": [{"instruction": "Create one reachable place."}],
    }})

    class God:
        calls = 0

        def complete_json(self, **kwargs):
            self.calls += 1
            return {
                "intent_type": "propose_entity", "entity_type": "location",
                "name": f"Review Outpost {self.calls}", "description": "A reachable relay outpost.",
                "state": {"routes": ["relay_station"]},
            }

    god = God()
    for number in (1, 2):
        with platform.store.transaction():
            platform.store.repositories.evolution.put_evolution_task(
                f"separate:{number}", "god", "god", "god_structural", number, 0,
            )
        run_simulation(platform, 1, providers={"god": god})
    assert god.calls == 2
    assert [row["status"] for row in task_rows(platform, "god_structural")] == ["completed", "completed"]
    for number in (1, 2):
        assert platform.targets.canonical_id(f"Review Outpost {number}")


def test_configured_story_awards_locked_behavior_to_audience(open_world):
    platform = open_world("starter_village")
    store = platform.store
    with store.transaction():
        store.repositories.memory.merge_knowledge_fact(
            "fei_lan", "explored:greywood_edge:route", {"fact": "Greywood reaches the quarry."},
        )
    source = emit(platform, "exploration.completed", "fei_lan", summary="Greywood reaches the quarry.")
    for actor in ("fei_lan", "lu_xingzhou"):
        assert "recover_caravan_ledger" not in store.repositories.entities.get_agent(actor).get("unlocked_bt_ids", [])
    result = platform.submit_story_beat("story", {"beat": "Follow the Greywood caravan trail"}, source_event_ids=[source])
    assert result["status"] == "accepted", result
    for actor in ("fei_lan", "lu_xingzhou"):
        assert "recover_caravan_ledger" in store.repositories.entities.get_agent(actor).get("unlocked_bt_ids", [])


def test_each_completed_goal_wakes_its_owner_once(open_world):
    platform = open_world("starter_village")
    for actor in ("fei_lan", "lu_xingzhou"):
        assert platform.submit_goal_update(actor, "close-route", "Finish checking the trail.", "completed", 0.8)["status"] == "accepted"
    platform.step()
    platform.step()
    rows = task_rows(platform, "trigger:goal_completed")
    assert len(rows) == 4
    assert {row["actor_id"] for row in rows} == {"fei_lan", "lu_xingzhou"}
    queued = [task for task in platform.ready_evolution_tasks() if task["task_type"] == "trigger:goal_completed"]
    assert {(task["role"], task["actor_id"]) for task in queued} == {
        (role, actor) for role in ("agent_decision", "agent_reflection") for actor in ("fei_lan", "lu_xingzhou")
    }
    assert len({task["source_event_id"] for task in queued}) == 2


def test_configured_decision_wake_counts_only_matching_evidence_per_resident(open_world):
    platform = open_world()
    configure(platform, wakes=[{"on": "review.requested", "for": "agent_decision", "count": 2, "external": True}])
    emit(platform, "unrelated.event", publish=True)
    first = emit(platform, "review.requested", publish=True)
    emit(platform, "review.requested", "mei_lan", publish=True)
    assert platform.ready_evolution_tasks() == []
    second = emit(platform, "review.requested", publish=True)
    (task,) = platform.ready_evolution_tasks()
    assert task["actor_id"] == "luo_shan"
    assert [item["event_id"] for item in task["source_events"]] == [first, second]


def test_accepted_chapter_wakes_god_with_activation_evidence(open_world):
    platform = open_world()
    configure(platform, wakes=[{"on": "story.beat.activated", "for": "god"}])
    text = "An old dry canal was discovered."
    source = emit(platform, "exploration.completed", summary=text)
    result = platform.submit_story_beat("story", chapter(text), source_event_ids=[source])
    assert result["status"] == "accepted", result
    (task,) = platform.ready_evolution_tasks()
    assert task["role"] == "god"
    assert task["source_event_id"] == result["event_id"]
    private_marker = "A chapter detail reserved for the named reader."
    emit(platform, "inspection.recorded", visibility="private", summary=private_marker)
    turn = AgentBridge(platform, Wait()).run(role="god", actor_id="god", source_event_id=result["event_id"])
    assert private_marker not in turn.prompt_history[0]
    assert text not in str(turn.initial_context["triggering_evidence"][0]["summary"])
    assert turn.initial_context["triggering_evidence"][0]["event_type"] == "story.beat.activated"


def test_private_receipts_do_not_count_toward_a_world_wake(open_world):
    platform = open_world()
    configure(platform, wakes=[{"on": "inspect.proof", "for": "god", "count": 2}])
    emit(platform, "inspect.proof", publish=True, visibility="private", summary="private inspection")
    first = emit(platform, "inspect.proof", publish=True, summary="first public inspection")
    assert not platform.ready_evolution_tasks()
    second = emit(platform, "inspect.proof", publish=True, summary="second public inspection")
    (task,) = platform.ready_evolution_tasks()
    assert [row["event_id"] for row in task["source_events"]] == [first, second]


def test_world_trigger_dispatches_the_named_task_to_its_configured_role(open_world):
    from copy import deepcopy

    platform = open_world()
    metadata = platform.store.repositories.metadata
    with platform.store.transaction():
        roles = metadata.get("evolution")["agent_roles"]
        roles["district_builder"] = {**deepcopy(roles["god"]), "tools": ["wait"], "world_read_tools": [],
                                     "objective": "Wait until surveyors publish results.",
                                     "task_runtime": {"inspect_capacity": {"max_iterations": 1}}}
        roles["god"]["task_runtime"]["inspect_capacity"] = {}
        roles["god"]["default"] = True
        metadata.set("evolution", normalize_evolution_config({"agent_roles": roles, "triggers": [
            {"id": "district_survey", "when": "true", "invoke": ["district_builder/inspect_capacity"]},
        ]}))
    turns = []
    run_simulation(platform, 1, providers={"district_builder": Wait()}, turn_observer=lambda turn, _: turns.append(turn))
    turn, = turns
    assert turn.task_type == "inspect_capacity" and turn.result["status"] == "wait"
    assert "Wait until surveyors publish results." in turn.prompt_history[0]
    assert [tool["name"] for tool in turn.initial_context["tools"]] == ["wait"]


def test_concurrent_story_submissions_publish_one_activation(open_world):
    platform = open_world()
    text = "An old dry canal was discovered."
    source = emit(platform, "exploration.completed", summary=text)
    different_connection = Platform(platform.store.db_path)
    start = Barrier(2)

    def submit(world):
        start.wait(timeout=5)
        return world.submit_story_beat("story", chapter(text), source_event_ids=[source])["status"]

    try:
        with ThreadPoolExecutor(2) as pool:
            statuses = list(pool.map(submit, (platform, different_connection)))
        assert sorted(statuses) == ["accepted", "wait"]
        rows = platform.store.repositories.events.recent_events_by_types(["story.beat.activated"])
        assert len(rows) == 1
    finally:
        different_connection.close()


def test_completed_assignment_closes_already_scheduled_retry(open_world):
    platform = open_world()
    result = platform.submit_definition_proposal("god", {
        "definition_type": "behavior", "name": "Audit the old road", "assign_to": ["梅岚"],
        "definition": {
            "entry_conditions": ["actor.alive"],
            "summary": "Walk the old road.",
            "nodes": [{"type": "action", "action_id": "Travel To", "parameters": {"location_id": "旧商路"}}],
            "success_results": ["arrived"], "failure_results": ["blocked"],
        },
    })
    assert result["status"] == "accepted", result
    task = next(item for item in platform.ready_evolution_tasks() if item["task_type"].startswith("behavior_assigned:"))
    platform.retry_evolution_task(task["task_id"], 300, "Previously deferred")
    request = BehaviorIntent(
        actor_id="mei_lan", behavior_ref=task["task_type"].replace("behavior_assigned:", "behavior:"),
        target={}, parameters={}, reason="Complete the assignment.", confidence=1.0, intent_id="finish-assignment",
    )
    outcome = platform.submit_behavior(request)
    assert outcome["status"] == "accepted", outcome
    for _ in range(30):
        platform.step()
        assignment = platform.store.repositories.entities.get_agent("mei_lan")["behavior_assignments"][-1]
        if assignment["status"] == "completed":
            break
    assert assignment["status"] == "completed"
    assert task_rows(platform, task["task_type"])[0]["status"] == "completed"


def test_event_wait_also_defers_the_next_idle_decision(open_world):
    platform = open_world()
    configure(platform, wakes=[{"on": "review.requested", "for": "agent_decision", "external": True}])
    emit(platform, "review.requested", publish=True)
    turns = []
    observe = lambda turn, actor: turns.append(turn.task_type) if actor == "luo_shan" else None
    run_simulation(platform, 1, providers={"agent_decision": Wait()}, turn_observer=observe)
    run_simulation(platform, 1, providers={"agent_decision": Wait()}, turn_observer=observe)
    assert turns == ["event:review.requested"]


def test_director_finds_distinct_gap_evidence_behind_repeated_events(open_world):
    platform = open_world()
    configure(platform, director={
        "cadence": 1, "targets": ["place"], "narrative_direction": True,
        "context_events": ["shop.ready"],
        "gaps": [{"id": "shops", "label": "Two stalls ready", "targets": ["place"], "events": ["shop.ready"],
                  "count": 2, "distinct_by": "stall", "within": "2d"}],
    })
    first = emit(platform, "shop.ready", stall="west")
    for _ in range(48):
        emit(platform, "shop.ready", stall="east")

    class Director:
        def complete_json(self, **kwargs):
            return {"target_cell": "place", "gap_id": "shops", "source_event_id": first,
                    "objective": "Give both stalls a shared receiving point.",
                    "reason": "The first receipt and repeated east stall receipt show separate operators.",
                    "player_choice": "Pool deliveries or continue separate collection."}

    run_simulation(platform, 1, providers={"director": Director()})
    assert platform.store.repositories.metadata.get("season_plan")["mainline"]["source_event_id"] == first


def test_story_expires_repeatable_chapter_before_next_projection(open_world):
    platform = open_world("riverbend_market")
    source = emit(platform, "shop.ready", None, summary="A shop is ready.")
    beat = {"beat": "一家店备好了"}
    assert platform.submit_story_beat("story", beat, source_event_ids=[source])["status"] == "accepted"
    with platform.store.transaction():
        platform.store.repositories.metadata.set("world_minute", 719)
    platform.step()
    source = emit(platform, "shop.ready", None, summary="Another shop is ready.")
    view = platform.view.build_decision_view("story", role="story", source_event_id=source)
    assert beat["beat"] in {choice["choice"] for choice in view["story_beats"]}
    assert platform.submit_story_beat("story", beat, source_event_ids=[source])["status"] == "accepted"


def test_story_commits_the_fallback_evidence_seen_by_the_model(open_world):
    platform = open_world()
    text = "An old dry canal was discovered."
    source = emit(platform, "exploration.completed", summary=text)
    for _ in range(31):
        emit(platform, "idle.tick")

    class Story:
        def complete_json(self, **kwargs):
            assert text in kwargs["context"]
            emit(platform, "exploration.completed", summary="A different site was inspected.")
            return {"intent_type": "propose_story_beat", **chapter(text)}

    turn = AgentBridge(platform, Story(), max_iterations=1).run(role="story", actor_id="story")
    assert turn.result["status"] == "accepted", turn.result
    (event,) = platform.store.repositories.events.events_by_ids([turn.result["event_id"]])
    assert event["source_event_id"] == source


def test_unrelated_failure_does_not_block_open_emergent_chapter(open_world):
    platform = open_world()
    text = "An old dry canal was discovered."
    source = emit(platform, "exploration.completed", summary=text)
    result = platform.submit_story_beat("story", chapter(text, goal_hint="Investigate the canal."), source_event_ids=[source])
    assert result["status"] == "accepted", result
    failed = emit(platform, "behavior.failed", behavior_id="unrelated_maintenance")
    with platform.store.transaction():
        platform._services["activity"]._block_story_beats_for_failed_followup(
            "luo_shan", "unrelated_maintenance", 0, failed, "failed",
        )
    (event,) = platform.store.repositories.events.events_by_ids([result["event_id"]])
    assert platform.store.repositories.metadata.get("story_state")[event["beat_id"]]["status"] == "active"
    assert "Investigate the canal." in platform.store.repositories.entities.get_agent("luo_shan")["story_goals"]


def test_old_evidence_cannot_reactivate_after_chapter_catalog_rotation(open_world):
    platform = open_world()
    for index in range(65):
        suffix = chr(65 + index // 26) + chr(65 + index % 26)
        summary = f"The relay recorded signal {suffix}."
        source = emit(platform, "exploration.completed", summary=summary, source_id=suffix)
        if index == 0:
            first = (source, summary)
        result = platform.submit_story_beat("story", chapter(summary), source_event_ids=[source])
        assert result["status"] == "accepted", result
    assert len(platform.store.repositories.metadata.get("story_state")["emergent_beats"]) == 64
    assert platform.submit_story_beat("story", chapter(first[1]), source_event_ids=[first[0]])["status"] == "wait"


def test_named_decision_wake_respects_its_subscription(open_world):
    platform = open_world()
    configure(platform, wakes=[{"on": "review.requested", "for": "梅岚", "count": 2, "external": True}])
    emit(platform, "unrelated.event", publish=True)
    first = emit(platform, "review.requested", publish=True)
    assert platform.ready_evolution_tasks() == []
    second = emit(platform, "review.requested", publish=True)
    (task,) = platform.ready_evolution_tasks()
    assert task["actor_id"] == "mei_lan"
    assert [item["event_id"] for item in task["source_events"]] == [first, second]


def test_story_wake_failure_rolls_back_activation_and_audience_effects(open_world, monkeypatch):
    platform = open_world()
    text = "An old dry canal was discovered."
    source = emit(platform, "exploration.completed", summary=text)

    def fail_wake(*args):
        raise RuntimeError("Wake write failed")

    monkeypatch.setattr(platform._service_context.dependencies["wakes"], "configured", fail_wake)
    with pytest.raises(RuntimeError, match="Wake write failed"):
        platform.submit_story_beat("story", chapter(text, goal_hint="Investigate the canal."), source_event_ids=[source])

    assert not platform.store.repositories.metadata.get("story_state")
    assert not platform.store.repositories.events.recent_events_by_types(["story.beat.activated"])
    assert not platform.store.repositories.entities.get_agent("luo_shan").get("story_goals")
    assert not list(platform.store.connection.execute("SELECT intent_id FROM intent WHERE intent_type='propose_story_beat'"))
