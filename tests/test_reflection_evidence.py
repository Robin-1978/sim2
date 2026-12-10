"""Both reflection gates accept the same evidence: an outcome, a memory or one meaningful event."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from sim2.bridge.intent_gateway import AgentIntentGateway
from sim2.platform.memory.reflection import MEANINGFUL_REFLECTION_EVENTS
from sim2.bridge.tool_executor import AgentToolExecutor
from sim2.platform.instances.service import create_instance
from sim2.platform.runtime import Platform
from sim2.bridge.prompts.renderer import render_context

EXPECTED_EVENTS = {
    "behavior.completed",
    "behavior.failed",
    "behavior.interrupted",
    "dialogue.completed",
    "trade.completed",
    "trade.offer_created",
    "trade.countered",
    "exploration.completed",
    "research.completed",
    "object.recovered",
    "relationship.changed",
    "world.change.world_property",
}
# Events a world's own actions record, or a ledger change: not evidence of an experience.
OTHER_EVENTS = ("gate.inspected", "resource.changed")


def _tool_result(*, event_type: str | None = None, outcomes: bool = False, memories: bool = False) -> dict[str, Any]:
    """Call record_experience as a reflecting Agent whose recent history is exactly the given evidence."""

    events = [{"event_type": event_type}] if event_type else []
    platform = SimpleNamespace(
        evolution_config=lambda: {"agent_roles": {
            "agent_reflection": {"profile": "reflection", "tools": ["record_experience"]},
        }},
        memory=SimpleNamespace(reflection_inputs=lambda actor_id: {
            "recent_outcomes": [{"result": "done"}] if outcomes else [],
            "memories": [{"id": 1}] if memories else [],
            "recent_actions": events,
        }),
        submit_experience=lambda *args: {"status": "accepted"},
    )
    executor = AgentToolExecutor(platform, role="agent_reflection", actor_id="a")
    return executor.execute("record_experience", {"summary": "Waiting for the tide was right."})


def _view_has_evidence(**context: Any) -> bool:
    return AgentIntentGateway.reflection_has_evidence(context)


def test_the_meaningful_reflection_events_are_the_documented_set():
    assert MEANINGFUL_REFLECTION_EVENTS == EXPECTED_EVENTS


def test_both_gates_accept_every_meaningful_event():
    for event_type in sorted(EXPECTED_EVENTS):
        assert _tool_result(event_type=event_type)["status"] == "accepted", event_type
        assert _view_has_evidence(recent_actions=[{"event_type": event_type}]), event_type


def test_both_gates_refuse_other_events_and_say_why():
    for event_type in OTHER_EVENTS:
        refused = _tool_result(event_type=event_type)
        assert refused["status"] == "rejected" and refused["failed_check"] == "reflection_no_observed_result", event_type
        assert not _view_has_evidence(recent_actions=[{"event_type": event_type}]), event_type
    assert _tool_result()["status"] == "rejected"
    assert not _view_has_evidence()


def test_an_outcome_or_a_memory_is_enough_for_both_gates():
    assert _tool_result(outcomes=True)["status"] == "accepted"
    assert _tool_result(memories=True)["status"] == "accepted"
    assert _view_has_evidence(recent_outcomes=[{"result": "done"}])
    assert _view_has_evidence(memories=[{"id": 1}])


def test_reflection_can_cite_an_old_visible_outcome_by_id(tmp_path: Path) -> None:
    world = Path(__file__).parents[1] / "worlds" / "starter_village"
    platform = Platform(create_instance(world, "reflection-event-reference", tmp_path / "runtime"))
    try:
        events = platform.store.repositories.events
        with platform.store.transaction():
            event_id = events.append_event("behavior.completed", "lu_xingzhou", 0, {"result": "Water tested."})
            hidden_id = events.append_event("behavior.completed", "fei_lan", 0, {"result": "Private review."})
            for minute in range(1, 502):
                events.append_event("world_minute.advanced", None, minute, {"minute": minute})

        assert all(event["event_id"] != event_id for event in events.recent_events(limit=500))
        view = platform.view.build_decision_view("lu_xingzhou", role="agent_reflection")
        assert f"event:{event_id}" in render_context(view, "Reflect on an outcome.")
        summary = "Testing the water confirmed a result worth recalling."
        hidden = platform.submit_experience("lu_xingzhou", f"event:{hidden_id}", summary, 0.9, "confirmed")
        assert hidden["failed_check"] == "claim_evidence"
        visible = platform.submit_experience("lu_xingzhou", f"event:{event_id}", summary, 0.9, "confirmed")
        assert visible["status"] == "accepted"
        assert platform.store.repositories.memory.list_memories("lu_xingzhou", limit=1)[0]["source_event_id"] == event_id
    finally:
        platform.close()


def test_belief_revision_preserves_identity_across_model_entry_points(tmp_path: Path) -> None:
    world = Path(__file__).parents[1] / "worlds" / "three_lanterns_town"
    platform = Platform(create_instance(world, "revise-belief", tmp_path))
    try:
        actor = "mei_lan"
        entities = platform.store.repositories.entities
        tool = AgentToolExecutor(platform, role="agent_reflection", actor_id=actor)
        statement = "Trust the cistern ledger."
        assert tool.execute("update_belief", {"statement": statement, "confidence": 0.9})["status"] == "accepted"
        with platform.store.transaction():
            agent = entities.get_agent(actor)
            original = agent["beliefs"][-1]["id"]
            agent["beliefs"].append({"id": "legacy-copy", "statement": statement.upper(), "confidence": 0.7})
            entities.update_agent(actor, agent)
        assert tool.execute("update_belief", {"statement": statement.lower(), "confidence": 0.2})["status"] == "accepted"
        beliefs = entities.get_agent(actor)["beliefs"]
        assert [(b["id"], b["confidence"]) for b in beliefs if b["statement"].lower() == statement.lower()] == [(original, 0.2)]
        assert tool.execute("update_belief", {"previous_statement": statement, "confidence": 0.3})["status"] == "accepted"
        assert entities.get_agent(actor)["beliefs"][-1]["statement"] == statement.lower()
        view = platform.view.build_decision_view(actor, role="agent_reflection")
        prompt = render_context(view, "Reflect on the cistern.")
        assert statement.lower() in prompt and "previous_statement" in prompt
        revision = {"intent_type": "update_belief", "previous_statement": statement, "statement": "Check the seal first.", "confidence": 0.6}
        gateway = AgentIntentGateway(platform)
        assert gateway.submit("agent_reflection", actor, revision)["belief_id"] == original
        assert gateway.submit("agent_reflection", actor, revision)["failed_check"] == "previous_statement"
        beliefs = entities.get_agent(actor)["beliefs"]
        assert len(beliefs) == 2
        assert beliefs[-1]["statement"] == revision["statement"]
        event = platform.store.repositories.events.recent_events(limit=10)
        assert all(item["belief_id"] == original for item in event if item["event_type"] == "belief.updated")
    finally:
        platform.close()


def test_beliefs_distinguish_a_visible_source_from_a_personal_judgment(tmp_path: Path) -> None:
    world = Path(__file__).parents[1] / "worlds" / "starter_village"
    platform = Platform(create_instance(world, "belief-basis", tmp_path))
    try:
        actor = "lu_xingzhou"
        events = platform.store.repositories.events
        with platform.store.transaction():
            visible = events.append_event("behavior.completed", actor, 0, {"result": "Sample taken."})
            hidden = events.append_event("behavior.completed", "fei_lan", 0, {"result": "Different result."})
        tool = AgentToolExecutor(platform, role="agent_reflection", actor_id=actor)
        judgment = {"statement": "The well probably needs testing.", "confidence": 0.9}
        for source in (f"event:{hidden}", "behavior.completed", "event:9999999"):
            assert tool.execute("update_belief", {**judgment, "event_ref": source})["failed_check"] == "belief_source"
        accepted = tool.execute("update_belief", {**judgment, "event_ref": f"event:{visible}"})
        assert accepted["status"] == "accepted"
        belief_id = platform.store.repositories.entities.get_agent(actor)["beliefs"][-1]["id"]

        def belief():
            rows = platform.view.build_decision_view(actor, role="agent_reflection")["identity"]["beliefs"]
            return next(b for b in rows if b["id"] == belief_id)

        assert (belief()["basis"], belief()["source_event_id"]) == ("cited_event", visible)
        tool.execute("update_belief", {"previous_statement": judgment["statement"], "confidence": 0.6})
        assert belief()["source_event_id"] == visible
        tool.execute("update_belief", {"previous_statement": judgment["statement"], "statement": "I prefer the river.", "confidence": 1.0})
        assert belief()["basis"] == "personal_judgment" and "source_event_id" not in belief()
        revised = next(e for e in events.recent_events(limit=10) if e["event_type"] == "belief.updated")
        assert revised["basis"] == "personal_judgment" and "source_event_id" not in revised
    finally:
        platform.close()


@pytest.mark.parametrize("via_tool", [False, True], ids=["intent", "tool"])
def test_belief_alias_and_confidence_only_revision_have_consistent_feedback(tmp_path: Path, via_tool: bool):
    from contextlib import closing
    from sim2.agents.session import AgentTurn
    from sim2.bridge.quality import evaluate_turn
    from worlds import world_path

    actor = "mei_lan"
    with closing(Platform(create_instance(world_path("three_lanterns_town"), "belief-alias", tmp_path))) as platform:
        tool = AgentToolExecutor(platform, role="agent_reflection", actor_id=actor)
        gateway = AgentIntentGateway(platform)

        def update(args):
            if via_tool:
                return tool.execute("update_belief", args)
            return gateway.submit("agent_reflection", actor, {"intent_type": "update_belief", **args})

        assert update({"belief": "先查账", "confidence": 0.5})["status"] == "accepted"
        view = platform.view.build_decision_view(actor, role="agent_reflection")
        revision = {"previous_statement": "先查账", "confidence": 0.8}
        result = update(revision)
        assert result["status"] == "accepted"
        assert update({**revision, "previous_statement": "未知判断"})["failed_check"] == "previous_statement"
        step = ({"step": "tool", "name": "update_belief", "arguments": revision} if via_tool else
                {"step": "intent", "response": {"intent_type": "update_belief", **revision}})
        turn = AgentTurn("agent_reflection", "daily_reflection", {}, result, 1, [{**step, "result": result}],
                         initial_context={**view, "prompt_profile": "agent_reflection"})
        quality = evaluate_turn(turn, view)
        assert quality["passed"] and any(check["name"] == "reflection_revises_existing_belief" for check in quality["checks"])
