from pathlib import Path

import pytest
import yaml

from sim2.agents.engine import AgentEngine
from sim2.bootstrap.service import create_instance
from sim2.platform.runtime import Platform
from sim2.simulation.runner import SimulationRunner
from sim2.world_builder.service import WorldBuilderService

ROOT = Path(__file__).resolve().parents[1]
MESSAGE = {"recipient": "费兰", "topic": "route", "message": "I will check the route."}
WAIT = {"intent_type": "wait", "reason": "No further work is required."}


class Provider:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []

    def complete_json(self, *, system, context, tools=None, messages=None):
        self.calls.append((context, tools, list(messages or [])))
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response() if callable(response) else response


def native(name, arguments, call_id):
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}


@pytest.fixture
def village(tmp_path):
    platform = Platform(create_instance(ROOT / "worlds" / "starter_village", "agent-boundaries", tmp_path))
    try:
        yield platform
    finally:
        platform.close()


@pytest.mark.parametrize("response", [
    {"intent_type": "send_message", **MESSAGE},
    {"tool_call": {"name": "send_message", "arguments": MESSAGE}},
    {"tool_calls": [native("send_message", MESSAGE, "message")]},
])
@pytest.mark.parametrize("allowed", [True, False])
def test_all_submission_formats_obey_role_tools(village, response, allowed):
    memory = village.store.repositories.memory
    config = memory.get_prompt("agent")
    config["agent_prompt"]["tool_policy"]["agent_decision"] = ["send_message", "wait"] if allowed else ["wait"]
    with village.store.transaction():
        memory.put_prompt("agent", config)
    provider = Provider(response, WAIT)
    turn = AgentEngine(village, provider).run(role="agent_decision", actor_id="yu_ge")
    assert village.store.connection.execute("SELECT count(*) FROM dialogue_exchange").fetchone()[0] == allowed
    assert turn.result["status"] == ("accepted" if allowed else "wait")
    if not allowed:
        assert turn.transcript[1]["result"]["failed_check"] == "task_tool"


@pytest.mark.parametrize("second_args", [{**MESSAGE, "message": "Another reply."}, "{"])
def test_native_batch_respects_one_submission_and_recovers_from_malformed_call(village, second_args):
    response = {"tool_calls": [native("send_message", MESSAGE, "first"), native("send_message", second_args, "second")]}
    provider = Provider(response, WAIT)
    turn = AgentEngine(village, provider).run(role="agent_decision", actor_id="yu_ge", task_type="instant:dialogue.completed")
    count = village.store.connection.execute("SELECT count(*) FROM dialogue_exchange").fetchone()[0]
    if isinstance(second_args, str):
        assert count == 0
        assert turn.result["status"] == "wait"
        assert "tool_arguments" in provider.calls[1][0]
    else:
        assert count == 1
        assert turn.result["status"] == "accepted"
        assert turn.transcript[-1]["result"]["failed_check"] == "turn_already_submitted"


def test_pending_interaction_retries_after_provider_failure_and_event_backlog(village):
    sent = village.submit_dialogue("fei_lan", "yu_ge", "route", "Please check the route.")
    events = village.store.repositories.events
    with village.store.transaction():
        for _ in range(101):
            events.append_event("test.unrelated", None, 0, {})
    failure = Provider(RuntimeError("temporary provider failure"))
    report = SimulationRunner(village, {"agent_decision": failure}).resolve_pending_interactions()
    assert report.rejected_turns == 1
    assert events.pending_interactions()[0]["event_id"] == sent["event_id"]

    recovered = Provider(WAIT)
    report = SimulationRunner(village, {"agent_decision": recovered}).resolve_pending_interactions()
    assert report.decisions == 1
    assert report.interaction_replies_suppressed == 0
    assert not events.pending_interactions()


def test_interaction_recovers_without_repeating_a_committed_reply(village):
    original = village.submit_dialogue("fei_lan", "yu_ge", "route", "Please check the route.")
    competing_platform = Platform(village.store.db_path)
    competing = Provider(WAIT)
    runner = SimulationRunner(competing_platform, {"agent_decision": competing})

    def reply_during_competing_drain():
        report = runner.resolve_pending_interactions()
        assert report.stop_reason == "interaction_pending"
        assert competing.calls == []
        return {"intent_type": "send_message", **MESSAGE}

    def interrupted_observer(turn, actor_id):
        raise RuntimeError("interrupted after commit")

    try:
        provider = Provider(reply_during_competing_drain)
        with pytest.raises(RuntimeError, match="interrupted after commit"):
            SimulationRunner(village, {"agent_decision": provider}, turn_observer=interrupted_observer).resolve_pending_interactions()
        pending = competing_platform.store.repositories.events.pending_interactions()
        assert len(pending) == 1
        assert pending[0]["event_id"] != original["event_id"]
        assert runner.resolve_pending_interactions().decisions == 1
        assert village.store.connection.execute("SELECT count(*) FROM dialogue_exchange").fetchone()[0] == 2
    finally:
        competing_platform.close()


def test_interaction_view_does_not_compile_behaviors(village, monkeypatch):
    def compile_behavior(*args, **kwargs):
        pytest.fail("interaction read the planning catalog")

    monkeypatch.setattr(village.view, "_compile_behavior", compile_behavior)
    provider = Provider(WAIT)
    turn = AgentEngine(village, provider).run(
        role="agent_decision", actor_id="yu_ge", task_type="instant:dialogue.completed",
        interaction={"from": "费兰", "topic": "route", "message": "Check the route."},
    )
    assert turn.result["status"] == "wait"
    assert "Check the route." in provider.calls[0][0]
    assert not turn.initial_context["executable_behaviors"]


def test_world_builder_entry_requires_exact_runtime_validation(village):
    template = yaml.safe_load((ROOT / "examples" / "orbital-world-template.yaml").read_text())
    dead_start = yaml.safe_load((ROOT / "examples" / "orbital-world-template.yaml").read_text())
    dead_start["behavior_trees"][0]["entry_conditions"] = ["actor.state.charge < 0"]

    provider = Provider(
        {"intent_type": "submit_world_template", "template": template},
        {"tool_call": {"name": "validate_world_template", "arguments": {"template": dead_start}}},
        {"tool_call": {"name": "submit_world_template", "arguments": {"template": dead_start}}},
        WAIT,
    )
    turn = AgentEngine(village, provider).run(role="world_builder", actor_id="world_builder")
    assert turn.result["status"] == "wait"
    assert turn.transcript[1]["result"]["failed_check"] == "not_exact_validated_template"
    assert any("no executable initial behavior" in error for error in turn.transcript[3]["result"]["errors"])
    assert turn.transcript[5]["result"]["failed_check"] == "not_exact_validated_template"
    assert village.store.connection.execute("SELECT count(*) FROM event_log WHERE event_type='world.template.accepted'").fetchone()[0] == 0

    provider = Provider(
        {"tool_calls": [native("validate_world_template", {"template": template}, "validate"),
                        native("submit_world_template", {"template": dead_start}, "changed")]},
        {"tool_calls": [native("submit_world_template", {"template": template}, "exact")]},
    )
    draft = WorldBuilderService(provider).build("An orbital relay")
    assert draft.iterations == 2
    assert [row["tool_call_id"] for row in provider.calls[1][2] if row["role"] == "tool"] == ["validate", "changed"]


def test_legacy_interaction_acknowledgements_survive_queue_upgrade(village):
    handled = village.submit_dialogue("fei_lan", "yu_ge", "route", "The road is clear.")
    pending = village.submit_dialogue("fei_lan", "yu_ge", "ledger", "Please bring the ledger.")
    with village.store.transaction():
        village.store.repositories.metadata.set("runtime_scheduler_state", {"interaction_events_seen": [handled["event_id"]]})

    provider = Provider(WAIT)
    report = SimulationRunner(village, {"agent_decision": provider}).resolve_pending_interactions()
    assert report.decisions == 1
    assert "Please bring the ledger." in provider.calls[0][0]
    assert "The road is clear." not in provider.calls[0][0].split("</incoming_interaction>")[0].split("<incoming_interaction>")[-1]
    assert village.store.repositories.metadata.get("interaction_event_cursor") == pending["event_id"]
    assert not village.store.repositories.events.pending_interactions()
