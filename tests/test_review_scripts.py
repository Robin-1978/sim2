import json
import sys
from contextlib import closing
from types import SimpleNamespace

from scripts import export_timeline, review_agent_sessions, test_parallel, verify_core_interaction
from sim2.platform.instances.service import create_instance
from sim2.platform.runtime import Platform
from worlds import world_path


def test_timeline_export_reads_canonical_event_metadata_and_actor_names(tmp_path):
    db = create_instance(world_path("social_authority_probe"), "log-test", tmp_path)
    with closing(Platform(db)) as platform:
        repo = platform.store.repositories.events
        with platform.store.transaction():
            event_id = repo.append_event("behavior.completed", "tomas", 3, {
                "event_id": 99999, "world_minute": 100, "actor_id": "mira", "event_type": "wrong", "result": "delivered",
            })
        for row in (repo.events_by_ids([event_id])[0], repo.recent_events()[0], repo.recent_behavior_outcomes()[0]):
            assert (row["event_id"], row["actor_id"], row["event_type"], row["world_minute"]) == (event_id, "tomas", "behavior.completed", 3)
        with platform.store.transaction():
            repo.append_event("behavior.completed", "tomas", 4, {"result": "last delivery"})
    output = export_timeline.export_timeline(db, tmp_path / "timeline.md").read_text()
    assert "Minute 3 · behavior.completed · Tomas" in output
    assert "last delivery" in output


def test_review_records_selected_provider_and_actual_prompt(tmp_path, monkeypatch):
    calls = []

    class Provider:
        def complete_json(self, *, system, context, **kwargs):
            calls.append(context)
            return {"intent_type": "wait", "reason": "Waiting for the next shift."}

    class Router:
        config = SimpleNamespace(providers={"fixture": SimpleNamespace(model="fixture-model")})

        def new_provider_for_name(self, name, *, role):
            assert (name, role) == ("fixture", "agent_decision")
            return Provider()

    (tmp_path / "worlds").symlink_to(world_path("starter_village").parent)
    monkeypatch.setattr(review_agent_sessions, "__file__", str(tmp_path / "scripts/review.py"))
    monkeypatch.setattr(review_agent_sessions.LLMRouter, "from_default_config", Router)
    monkeypatch.setattr(sys, "argv", ["review", "--provider", "fixture", "--agents", "lin_bo"])
    review_agent_sessions.main()
    report = json.loads((tmp_path / "artifacts/agent-session-review.json").read_text())
    assert (report["provider"], report["model"]) == ("fixture", "fixture-model")
    assert report["sessions"][0]["prompt"] == calls[0]


def test_core_probe_reaches_the_next_decision_and_god(monkeypatch, capsys):
    from sim2.infra.models.gateway import LLMRouter

    class Provider:
        def complete_json(self, **kwargs):
            return {"intent_type": "wait", "reason": "Waiting for more evidence."}

    monkeypatch.setattr(verify_core_interaction.LLMConfig, "load", lambda: SimpleNamespace(providers={}, roles={}))
    monkeypatch.setattr(LLMRouter, "new_provider_for_name", lambda *args, **kwargs: Provider())
    monkeypatch.setattr(sys, "argv", ["verify"])
    verify_core_interaction.main()
    report = json.loads(capsys.readouterr().out)
    assert report["reflection"]["outcome_event_id"] > 0
    assert report["reflection"]["outcomes"]
    assert report["next_decision"]["result"]["status"] == "wait"
    assert isinstance(report["reflection"]["memory_count"], int)
    assert {"quality", "result"} <= report["next_decision"].keys()
    assert {"quality", "result"} <= report["god"].keys()


def test_changed_tests_reject_unknown_revision(monkeypatch, capsys):
    import pytest

    monkeypatch.setattr(sys, "argv", ["test_parallel", "--changed", "--dry-run", "--since", "nonexistent-review-revision"])
    with pytest.raises(SystemExit) as error:
        test_parallel.main()
    assert error.value.code != 0
    assert "nonexistent-review-revision" in capsys.readouterr().err


def test_frontier_probe_is_importable_as_a_module():
    from scripts.verify_frontier_growth import frontier_template

    assert frontier_template()["world"]["id"] == "frontier_probe"


def test_diverted_river_probe_requires_growth_after_the_second_claim() -> None:
    from scripts import verify_diverted_river_evolution

    report = {
        "director": {"current_plan": {}, "last_completed_plan": {}, "plan_history": {"plan:1": {}}},
        "model_usage": {"calls": {"god": {"response": {"god_structural": 1}}}},
        "registrations": [{"event_id": 15, "definition_type": "action"}],
        "generated_behavior_uses": [],
        "story": [{"event_id": 30}],
        "source_events": [
            {"event_id": 10, "event_type": "river.supply.claim_resolved"},
            {"event_id": 20, "event_type": "river.supply.claim_resolved"},
            {"event_id": 25, "event_type": "river.delivery.settled"},
        ],
        "ledger": 950,
    }
    assert verify_diverted_river_evolution.flags(report) == ["no_structural_growth"]

    report["registrations"].append({"event_id": 21, "definition_type": "action"})
    assert verify_diverted_river_evolution.flags(report) == ["generated_content_not_used"]

    report["generated_behavior_uses"].append({"event_id": 19})
    assert verify_diverted_river_evolution.flags(report) == ["generated_content_not_used"]

    report["generated_behavior_uses"].append({"event_id": 31})
    assert verify_diverted_river_evolution.flags(report) == []

    report["generated_receipts"] = [{
        "event_id": 32,
        "unresolved_expressions": ["route_note"],
    }]
    assert verify_diverted_river_evolution.flags(report) == ["unresolved_public_event_expression"]

    report["generated_receipts"] = [{
        "event_id": 32,
        "unresolved_expressions": [],
        "matches_batch_fact": False,
    }]
    assert verify_diverted_river_evolution.flags(report) == ["generated_receipt_not_batch_fact"]

    report["generated_receipts"] = []
    report["director"] = {
        "cadence_minutes": 1440,
        "current_plan": {},
        "last_completed_plan": {},
        "plan_history": {},
    }
    report["world_minute"] = 780
    assert verify_diverted_river_evolution.flags(report) == []
    report["world_minute"] = 1440
    assert verify_diverted_river_evolution.flags(report) == ["no_director_plan"]


def test_diverted_river_probe_rejects_model_errors_and_budget_downgrades() -> None:
    from scripts import verify_diverted_river_evolution

    report = {
        "director": {"current_plan": {}, "last_completed_plan": {}, "plan_history": {"plan:1": {}}},
        "model_usage": {"calls": {
            "god": {"llm_error": {"god_structural": 1}},
            "story": {"model_request_budget": {"event_group:opening_chronicle": 1}},
        }},
        "registrations": [{"event_id": 21, "definition_type": "action"}],
        "generated_behavior_uses": [{"event_id": 31}],
        "generated_receipts": [],
        "story": [{"event_id": 30}],
        "source_events": [
            {"event_id": 10, "event_type": "river.supply.claim_resolved"},
            {"event_id": 20, "event_type": "river.supply.claim_resolved"},
            {"event_id": 25, "event_type": "river.delivery.settled"},
        ],
        "ledger": 950,
    }

    assert verify_diverted_river_evolution.flags(report) == [
        "model_call_error",
        "model_request_budget_downgrade",
    ]


def test_diverted_river_probe_finds_nested_unresolved_receipt_expressions() -> None:
    from scripts import verify_diverted_river_evolution

    assert verify_diverted_river_evolution.unresolved_expression_paths({
        "route_note": "context.args.route_note",
        "evidence": [{"actor": "actor.id"}],
    }) == ["route_note", "evidence[0].actor"]


def test_diverted_river_probe_does_not_truncate_evidence_to_the_latest_twenty() -> None:
    from scripts import verify_diverted_river_evolution

    observed = {}

    class Events:
        def recent_events_by_types(self, event_types, **kwargs):
            observed.update(kwargs)
            return [{"event_id": 1, "event_type": event_types[0]}]

    platform = SimpleNamespace(store=SimpleNamespace(repositories=SimpleNamespace(events=Events())))
    assert verify_diverted_river_evolution.event_rows(platform, ["behavior.completed"])[0]["event_id"] == 1
    assert observed["limit"] == 10000
    assert observed["oldest_first"] is True


def test_diverted_river_probe_finds_generated_receipts_with_new_event_names() -> None:
    from scripts import verify_diverted_river_evolution

    observed = {}

    class Events:
        def recent_events(self, **kwargs):
            observed.update(kwargs)
            return [
                {"event_id": 3, "action_id": "generated:receipt", "delivered": 4, "paid": 28},
                {"event_id": 2, "action_id": "configured:receipt", "delivered": 12, "paid": 84},
                {"event_id": 1, "action_id": "generated:receipt", "result": "completed"},
            ]

    platform = SimpleNamespace(store=SimpleNamespace(repositories=SimpleNamespace(events=Events())))
    rows = verify_diverted_river_evolution.generated_receipt_rows(
        platform, {"generated:receipt"},
    )
    assert [row["event_id"] for row in rows] == [3]
    assert observed["limit"] == 10000


def test_resident_probe_checks_each_lesson_in_its_authors_next_planning_prompt():
    from scripts.verify_all_agents import observe_reflection_handoff
    from sim2.agents.session import AgentTurn
    from sim2.bridge.prompts.formatting import memory_line

    handoffs = []
    memory = {"id": 11, "summary": "Carry water before the market opens."}
    reflection = AgentTurn("agent_reflection", "daily_reflection", {}, {"memory_id": 11}, 1)
    observe_reflection_handoff(handoffs, reflection, "keeper", 2880)
    plan = AgentTurn("agent_decision", "agent_plan_selection", {}, {}, 1,
                     initial_context={"memories": [memory]}, prompt_history=[memory_line(memory)])
    observe_reflection_handoff(handoffs, plan, "smith", 2881)
    assert handoffs[0]["next_decision_minute"] is None
    observe_reflection_handoff(handoffs, plan, "keeper", 2900)
    assert handoffs[0]["in_prompt"] is True
    observe_reflection_handoff(handoffs, reflection, "keeper", 5760)
    plan.prompt_history[0] = "The prompt was shortened."
    observe_reflection_handoff(handoffs, plan, "keeper", 5770)
    assert [(row["next_decision_minute"], row["in_prompt"]) for row in handoffs] == [(2900, True), (5770, False)]


def test_resident_probe_requires_an_observed_handoff_to_pass():
    from scripts.verify_all_agents import reflection_handoff_summary

    assert reflection_handoff_summary([])["status"] == "no_lessons_recorded"
    pending = [{"in_prompt": None}]
    assert reflection_handoff_summary(pending)["status"] == "awaiting_next_decision"
    sample = pending + [{"in_prompt": True}]
    assert reflection_handoff_summary(sample) == {"status": "observed", "visible": 1, "missing": 0, "pending": 1}
    assert reflection_handoff_summary(sample + [{"in_prompt": False}])["status"] == "missing_from_prompt"
