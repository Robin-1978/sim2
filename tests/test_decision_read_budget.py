from __future__ import annotations

from pathlib import Path

from sim2.bridge.agent import AgentBridge
from sim2.platform.instances.service import create_instance
from sim2.platform.runtime import Platform


class ReadThenChooseProvider:
    max_agent_iterations = 5
    max_read_tool_calls = 3

    def __init__(self, choice: str):
        self.choice = choice
        self.calls: list[dict] = []
        self.responses = [
            {"tool_call": {"name": "observe_nearby", "arguments": {"question": "What is visible here?"}}},
            {"tool_call": {"name": "inspect_entity", "arguments": {"entity": "旧商路", "question": "What is publicly visible?"}}},
            {"tool_call": {"name": "preview_behavior", "arguments": {"choice": choice}}},
            {"tool_call": {"name": "request_behavior", "arguments": {"choice": choice, "reason": "The listed behavior is executable and advances the current goal."}}},
        ]

    def complete_json(self, *, system, context, tools=None, messages=None):
        self.calls.append({"context": context, "tools": tools or []})
        return self.responses.pop(0)


class ReasonOnlyWaitProvider:
    max_agent_iterations = 3
    max_read_tool_calls = 3

    def complete_json(self, *, system, context, tools=None, messages=None):
        return {"reason": "No executable behaviors are available; wait for the world to change."}


def test_decision_can_read_several_distinct_facts_then_must_choose(tmp_path: Path) -> None:
    world = Path(__file__).parents[1] / "worlds" / "three_lanterns_town"
    platform = Platform(create_instance(world, "read-then-choose", tmp_path / "runtime"))
    try:
        choice = platform.view.build_decision_view("luo_shan", role="agent_decision")["executable_behaviors"][0]["choice"]
        provider = ReadThenChooseProvider(choice)
        turn = AgentBridge(platform, provider).run(
            role="agent_decision",
            actor_id="luo_shan",
            task_type="agent_plan_selection",
        )
        assert turn.result["status"] == "accepted", turn.result
        assert turn.iterations == 4
        assert "Read limit for this session: 3" in provider.calls[0]["context"]
        assert "Read limit for this session:" not in provider.calls[-1]["context"]
        assert "Decision guidance:" in provider.calls[1]["context"]
        final_tools = {item["function"]["name"] for item in provider.calls[-1]["tools"]}
        assert "request_behavior" in final_tools
        assert "observe_nearby" not in final_tools
        assert "inspect_entity" not in final_tools
        assert "preview_behavior" not in final_tools
    finally:
        platform.close()


def test_reason_only_no_behavior_response_closes_as_wait(tmp_path: Path) -> None:
    world = Path(__file__).parents[1] / "worlds" / "three_lanterns_town"
    platform = Platform(create_instance(world, "reason-only-wait", tmp_path / "runtime"))
    try:
        engine = AgentBridge(platform, ReasonOnlyWaitProvider())
        result = engine.intent_gateway.submit(
            "agent_decision",
            "luo_shan",
            {"reason": "No executable behaviors are available; wait for the world to change."},
            context={"executable_behaviors": []},
            task_type="agent_plan_selection",
        )
        assert result["status"] == "wait"
    finally:
        platform.close()



class GodReadProvider:
    max_agent_iterations = 3
    max_read_tool_calls = 1

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.responses = [
            {"tool_call": {"name": "observe_nearby", "arguments": {"question": "What is visible?"}}},
            {"intent_type": "wait", "reason": "The structural evidence is not ready."},
        ]

    def complete_json(self, *, system, context, tools=None, messages=None):
        self.calls.append({"context": context, "tools": tools or []})
        return self.responses.pop(0)


def test_god_read_budget_hides_read_tools_before_the_final_intent(tmp_path: Path) -> None:
    world = Path(__file__).parents[1] / "worlds" / "three_lanterns_town"
    platform = Platform(create_instance(world, "god-read-budget", tmp_path / "runtime"))
    try:
        provider = GodReadProvider()
        AgentBridge(platform, provider).run(role="god", actor_id="god", task_type="god_structural")
        assert len(provider.calls) == 2
        first_tools = {item["function"]["name"] for item in provider.calls[0]["tools"]}
        second_tools = {item["function"]["name"] for item in provider.calls[1]["tools"]}
        assert "observe_nearby" in first_tools
        assert "observe_nearby" not in second_tools
        assert "query_history" not in second_tools
        assert "propose_entity" in second_tools
    finally:
        platform.close()


def test_planning_wait_is_a_terminal_intent_even_with_available_work(tmp_path: Path) -> None:
    world = Path(__file__).parents[1] / "worlds" / "three_lanterns_town"
    platform = Platform(create_instance(world, "planning-wait", tmp_path))
    try:
        actor = "luo_shan"
        task = "agent_plan_selection"
        role = "agent_decision"
        view = platform.view.build_decision_view(actor, role=role)
        assert view["executable_behaviors"]
        response = {"intent_type": "wait", "reason": "等商队回来。"}
        provider = ReadThenChooseProvider("")
        provider.responses = [response]
        engine = AgentBridge(platform, provider)
        turn = engine.run(role=role, actor_id=actor, task_type=task)
        assert turn.iterations == len(provider.calls) == 1
        assert turn.result == {"status": "wait", "reason": response["reason"]}
        assert '{"intent_type":"wait"' in provider.calls[0]["context"]

        submit = engine.intent_gateway.submit
        assert submit(role, actor, response, context=view, task_type="event:alarm")["status"] == "wait"
        assert submit(role, actor, response, context=view, task_type="instant:player_dialogue.completed")["status"] == "wait"
        assert submit(role, actor, response, context=view, task_type=task,
                      allowed_tools=["request_behavior"])["failed_check"] == "task_tool"
        for payload in (
            {"intent_type": "request_behavior", "choice": "Wait"},
            {"choice": "Wait", "target": {"name": "旧商路"}},
            {"choice": "wait and see"},
        ):
            assert submit(role, actor, payload, context=view, task_type=task)["failed_check"] == "behavior_choice"

        # The same text can be an actual visible behavior in another world.
        ref = view["executable_behaviors"][0]["ref"]
        result = submit(role, actor, {"choice": "Wait"}, context={**view, "choice_refs": {"wait": ref}}, task_type=task)
        assert result["status"] == "accepted"
    finally:
        platform.close()


def test_final_read_preserves_preceding_behavior_rejection(tmp_path: Path) -> None:
    world = Path(__file__).parents[1] / "worlds" / "three_lanterns_town"
    platform = Platform(create_instance(world, "invalid-then-read", tmp_path))
    try:
        provider = ReadThenChooseProvider("")
        provider.max_agent_iterations = 2
        provider.responses = [
            {"choice": "unknown", "reason": "查一下。"},
            {"tool_call": {"name": "observe_nearby", "arguments": {"question": "What is visible?"}}},
        ]
        turn = AgentBridge(platform, provider).run(
            role="agent_decision", actor_id="luo_shan", task_type="agent_plan_selection",
        )
        assert turn.result["failed_check"] == "budget_exhausted"
        assert turn.result["last_failed_check"] == "behavior_choice"
    finally:
        platform.close()
