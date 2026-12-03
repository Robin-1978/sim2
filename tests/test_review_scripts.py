import json
import sys
from contextlib import closing
from types import SimpleNamespace

from scripts import export_timeline, review_agent_sessions, test_parallel, verify_core_interaction
from sim2.bootstrap.service import create_instance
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
    from sim2.llm.gateway import LLMRouter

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
