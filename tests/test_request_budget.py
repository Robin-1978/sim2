import json
from contextlib import closing
from pathlib import Path

import httpx
import pytest

from sim2.agents.engine import AgentEngine
from sim2.agents.quality import evaluate_turn
from sim2.agents.session import TOOL_RESULT_MAX_CHARS, model_tool_result
from sim2.infra.models.tool_protocol import trim_conversation_messages
from sim2.infra.models.tool_protocol import parse_tool_batch
from sim2.agents.tool_executor import AgentToolExecutor
from sim2.platform.instances.service import create_instance
from sim2.infra.models.budget import ContextBudgetExceeded, request_metrics
from sim2.infra.models.config import ProviderConfig
from sim2.infra.models.gateway import OpenAICompatibleProvider
from sim2.platform.runtime import Platform
from sim2.agents.prompts.renderer import render_context_with_metrics
from sim2.world_builder.service import WorldBuilderError, WorldBuilderService


class Provider:
    max_completion_tokens = 512
    context_window_tokens = 32768

    def __init__(self, responses):
        self.responses = iter(responses)
        self.requests = []

    def complete_json(self, *, system, context, tools=None, messages=None):
        self.requests.append((messages, tools))
        return next(self.responses)


@pytest.fixture
def platform(tmp_path):
    world = Path(__file__).parents[1] / "worlds" / "starter_village"
    with closing(Platform(create_instance(world, "request-budget", tmp_path))) as instance:
        yield instance


def test_full_request_budget_compacts_native_history_and_keeps_feedback(platform, monkeypatch):
    wait = {"intent_type": "wait", "reason": "No world change is needed."}
    responses = [
        {"tool_calls": [{"id": "read-1", "type": "function", "function": {"name": "observe_nearby", "arguments": "{}"}}]},
        {"tool_calls": [{"id": "read-2", "type": "function", "function": {"name": "inspect_entity", "arguments": '{"entity":"village_food"}'}}]},
        wait,
    ]
    monkeypatch.setattr(AgentToolExecutor, "execute", lambda self, tool, arguments: {
        "status": "ok", "message": "Water reserve was checked.", "events": [{"summary": "风暴" * 140}] * 6,
    })
    baseline = AgentEngine(platform, Provider(responses)).run(role="agent_decision", actor_id="su_wu")
    first_request = baseline.context_metrics[0]
    assert first_request["request_tool_tokens_est"] > 0
    assert first_request["request_message_tokens_est"] > first_request["estimated_tokens"]
    provider = Provider(responses)
    provider.context_window_tokens = baseline.context_metrics[1]["request_total_tokens_est"] + 400
    turn = AgentEngine(platform, provider).run(role="agent_decision", actor_id="su_wu")
    assert turn.result["status"] == "wait", turn.result
    assert len(provider.requests) == len(turn.context_metrics) == 3
    for (messages, tools), metrics in zip(provider.requests, turn.context_metrics):
        actual = request_metrics(messages, tools, window=provider.context_window_tokens, completion=512)
        assert metrics["request_total_tokens_est"] == actual["request_total_tokens_est"] <= provider.context_window_tokens
        assert not metrics["omitted_required"]
    assert turn.context_metrics[-1]["history_messages_omitted"] == 2
    assert "latest_platform_result" in turn.prompt_history[-1]
    assert "<decision>" in turn.prompt_history[-1]
    assert [message["tool_call_id"] for message in provider.requests[-1][0] if message["role"] == "tool"] == ["read-2"]


def test_impossible_request_reports_budget_and_never_calls_provider(platform):
    provider = Provider([])
    provider.context_window_tokens = 900
    turn = AgentEngine(platform, provider).run(role="agent_decision", actor_id="su_wu")
    assert turn.result["failed_check"] == "context_budget"
    assert turn.result["retryable"] is True
    assert evaluate_turn(turn, turn.initial_context)["grade"] == "context_budget"
    assert turn.iterations == 0 and not provider.requests
    assert turn.context_metrics[0]["omitted_required"]
    audit = platform.store.connection.execute("SELECT status FROM llm_call ORDER BY call_id DESC").fetchone()
    assert audit["status"] == "context_budget"


@pytest.mark.parametrize(("tool_limit", "expected"), [(None, 16), (4, 4)])
def test_structural_budget_respects_the_declared_role_limits(platform, tool_limit, expected):
    provider = Provider([{"intent_type": "wait", "reason": "No supported proposal."}])
    provider.max_agent_iterations = 13
    provider.max_read_tool_calls = 3
    provider.max_tool_calls = tool_limit
    turn = AgentEngine(platform, provider).run(role="god", actor_id="god", task_type="god_structural")
    assert turn.iteration_budget == 13
    metrics = turn.context_metrics[0]
    assert metrics["session_iterations_limit"] == 13
    assert metrics["session_tool_calls_limit"] == expected
    assert "</world_proposal_contract>" in turn.prompt_history[0]


def test_tool_budget_keeps_the_last_call_for_submission(platform):
    provider = Provider([
        {"tool": "observe_nearby", "arguments": {}},
        {"tool": "wait", "arguments": {"reason": "No action justified."}},
    ])
    turn = AgentEngine(platform, provider, max_tool_calls=1).run(role="agent_decision", actor_id="su_wu")
    assert turn.result["status"] == "wait"
    assert [step["result"].get("failed_check") for step in turn.transcript if step["step"] == "tool"] == ["read_budget", None]
    assert not any(tool["function"]["name"] == "observe_nearby" for tool in provider.requests[0][1])


def test_role_token_limit_applies_to_the_final_render_even_if_markers_fit(platform):
    metadata = platform.store.repositories.metadata
    with platform.store.transaction():
        rules = metadata.get("rules")
        rules["context_limits"] = {"roles": {"agent_decision": {"max_tokens": 128, "max_chars": 16000}}}
        metadata.set("rules", rules)
    provider = Provider([])
    turn = AgentEngine(platform, provider).run(role="agent_decision", actor_id="su_wu")
    assert turn.result["failed_check"] == "context_budget"
    assert not provider.requests
    assert turn.context_metrics[0]["max_tokens"] == 128


def test_trade_evidence_is_required_in_an_instant_turn(platform):
    with platform.store.transaction():
        entities = platform.store.repositories.entities
        agent = entities.get_agent("fei_lan")
        agent["inventory"]["grain"] = 2
        entities.put_agent("fei_lan", agent, agent["name"])
    offered = platform.create_trade_offer("fei_lan", "yu_ge", {"grain": 1}, {"water": 1})
    interaction = {"from": "费兰", "topic": "trade", "message": "Please decide.", "offer_id": offered["offer_id"]}
    context = platform.view.build_interaction_view("yu_ge", interaction, trade=True)
    context["interaction"] = interaction
    prompt, metrics = render_context_with_metrics(context, "Respond to this offer.", max_chars=1000, protect_required=True)
    choice = context["open_trade_offers"][0]["choice"]
    assert "open_trade_offers" in metrics["required_sections"]
    assert choice in prompt or "open_trade_offers" in metrics["omitted_required"]


class ContextOnlyProvider:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.prompts = []

    def complete_json(self, *, system, context):
        self.prompts.append(context)
        return next(self.responses)


def test_context_only_provider_sees_the_full_page_and_its_cursor(tmp_path):
    world = Path(__file__).parents[1] / "worlds" / "riverbend_market"
    provider = ContextOnlyProvider([
        {"tool": "query_behavior_catalog", "arguments": {"limit": 12}},
        {"intent_type": "wait", "reason": "I inspected the catalog."},
    ])
    with closing(Platform(create_instance(world, "context-only", tmp_path))) as instance:
        turn = AgentEngine(instance, provider).run(role="agent_decision", actor_id="ashi")
    latest = json.loads(provider.prompts[1].split("Latest conversation exchange:\n")[1])
    page = json.loads(latest[-1]["content"].removeprefix("Tool results: "))
    assert page["next_offset"] == len(page["behaviors"]) == 12
    assert turn.result["status"] == "wait"


def test_context_only_world_builder_retains_brief_and_feedback():
    provider = ContextOnlyProvider([{"intent_type": "wait", "reason": "Draft incomplete."}] * 2)
    with pytest.raises(WorldBuilderError):
        WorldBuilderService(provider, max_iterations=2).build("Build a riverside settlement.")
    assert "Build a riverside settlement." in provider.prompts[1]
    assert "tool_required" in provider.prompts[1]


def test_disabled_read_tools_are_absent_from_compact_behavior_instructions(tmp_path):
    provider = Provider([{"intent_type": "wait", "reason": "No further evidence is needed."}])
    world = Path(__file__).parents[1] / "worlds" / "windward_skyfall"
    with closing(Platform(create_instance(world, "no-read-hints", tmp_path))) as instance:
        turn = AgentEngine(instance, provider, max_read_tool_calls=0).run(role="agent_decision", actor_id="alan")
    assert turn.result["status"] == "wait"
    assert "<more_behaviors>" in turn.prompt_history[0]
    assert "query_behavior_catalog" not in turn.prompt_history[0]
    assert "preview_behavior" not in turn.prompt_history[0]


def test_world_index_can_follow_a_cursor_past_500(platform):
    with platform.store.transaction():
        metadata = platform.store.repositories.metadata
        config = metadata.get("evolution")
        config["agent_roles"]["god"]["tools"].append("query_world_index")
        metadata.set("evolution", config)
        for number in range(525):
            platform.store.repositories.entities.put_entity(f"index-{number}", "location", f"Paged location {number:03}", {})
    executor = AgentToolExecutor(platform, role="god", actor_id="god")
    page = executor.execute("query_world_index", {"query": "Paged location", "limit": 20, "offset": 500})
    assert page["next_offset"] == 520
    page = executor.execute("query_world_index", {"query": "Paged location", "limit": 20, "offset": page["next_offset"]})
    assert page["status"] == "ok"
    assert len(page["items"]) == 5 and page["next_offset"] is None


def test_request_budget_compacts_snapshot_after_accounting_for_tools(platform):
    wait = {"intent_type": "wait", "reason": "No world change is needed."}
    baseline = AgentEngine(platform, Provider([wait])).run(role="agent_decision", actor_id="su_wu")
    original = baseline.context_metrics[0]
    provider = Provider([wait])
    provider.context_window_tokens = original["request_total_tokens_est"] - 350
    turn = AgentEngine(platform, provider).run(role="agent_decision", actor_id="su_wu")
    assert turn.result["status"] == "wait", turn.result
    fitted = turn.context_metrics[0]
    assert fitted["request_total_tokens_est"] <= provider.context_window_tokens
    assert fitted["chars"] < original["chars"]
    assert not fitted["omitted_required"]


def test_direct_gateway_reserves_provider_output_override_before_transport(monkeypatch):
    config = ProviderConfig(
        "test", "openai_compatible", "https://example.invalid", "fake", context_window_tokens=1000,
        extra_body={"max_completion_tokens": 800, "response_format": {"type": "json_schema", "json_schema": {"name": "intent", "schema": {"type": "object"}}}},
    )
    provider = OpenAICompatibleProvider(config)
    monkeypatch.setattr(provider, "_post", lambda *_args, **_kwargs: pytest.fail("over-budget request reached transport"))
    call = {"system": "Policy", "context": "台风" * 200}
    budget = provider.completion_budget(**call)
    assert budget["completion_reserved_tokens"] == 800
    assert budget["request_response_schema_tokens_est"] > 0
    with pytest.raises(ContextBudgetExceeded):
        provider.complete_json(**call)


def test_count_limit_keeps_the_latest_parallel_tool_batch_together():
    prefix = [{"role": "system", "content": "policy"}, {"role": "user", "content": "snapshot"}]
    older = [{"role": "assistant", "content": "old"}, {"role": "user", "content": "old feedback"}]
    calls = [{"id": f"tool-{index}"} for index in range(7)]
    latest = [{"role": "assistant", "tool_calls": calls}] + [
        {"role": "tool", "tool_call_id": call["id"], "content": "{}"} for call in calls
    ]
    assert trim_conversation_messages(prefix + older + latest, max_tail=4) == prefix + latest
    assert trim_conversation_messages(prefix + older + latest, max_tail=len(latest) + 1) == prefix + latest


def test_react_extends_the_previous_request_prefix_and_keeps_live_feedback(platform):
    provider = Provider([
        {"tool_calls": [{"id": "look", "type": "function", "function": {"name": "observe_nearby", "arguments": "{}"}}]},
        {"intent_type": "wait", "reason": "No world change is needed."},
    ])
    turn = AgentEngine(platform, provider).run(role="agent_decision", actor_id="su_wu")
    first, tools = provider.requests[0]
    second, second_tools = provider.requests[1]
    assert second_tools == tools
    assert second[:len(first)] == first
    assert second[-2]["tool_call_id"] == "look"
    assert "latest_platform_result" in second[-1]["content"]
    assert "<decision>" in second[-1]["content"]
    assert [item["cache_snapshot_reused"] for item in turn.context_metrics] == [False, True]


def test_agent_can_follow_behavior_catalog_cursors_through_every_match(tmp_path):
    class PagingProvider:
        def __init__(self):
            self.pages = []

        def complete_json(self, *, system, context, tools=None, messages=None):
            offset = 0
            if self.pages:
                self.pages[-1] = json.loads(next(
                    message["content"] for message in reversed(messages) if message["role"] == "tool"
                ))
                offset = self.pages[-1]["next_offset"]
                if offset is None:
                    return {"intent_type": "wait", "reason": "The complete catalog was read."}
            self.pages.append(None)
            return {"tool_calls": [{
                "id": f"page-{offset}", "type": "function",
                "function": {
                    "name": "query_behavior_catalog",
                    "arguments": json.dumps({"offset": offset, "limit": 12}),
                },
            }]}

    world = Path(__file__).parents[1] / "worlds" / "riverbend_market"
    with closing(Platform(create_instance(world, "catalog-pages", tmp_path))) as instance:
        executor = AgentToolExecutor(instance, role="agent_decision", actor_id="ashi")
        provider = PagingProvider()
        turn = AgentEngine(instance, provider).run(role="agent_decision", actor_id="ashi")
        expected = []
        offset = 0
        while offset is not None:
            page = executor.execute("query_behavior_catalog", {"offset": offset, "limit": 12})
            expected.extend(row["choice"] for row in page["behaviors"])
            offset = page["next_offset"]
    assert turn.result["status"] == "wait"
    assert len(provider.pages[0]["behaviors"]) == 12
    actual = []
    for page in provider.pages:
        assert page["offset"] == len(actual)
        actual.extend(row["choice"] for row in page["behaviors"])
        assert page["next_offset"] == (len(actual) if len(actual) < page["matched"] else None)
    assert actual == expected


@pytest.mark.parametrize(("tool", "field"), [
    ("query_behavior_catalog", "behaviors"),
    ("query_world_index", "items"),
])
def test_result_size_limit_reopens_the_cursor_of_a_trimmed_final_page(tool, field):
    rows = [{"name": f"Row {index}", "details": ["细节" * 250] * 8} for index in range(5)]
    result = model_tool_result(tool, {"status": "ok", "offset": 17, field: rows, "next_offset": None})
    assert 0 < len(result[field]) < len(rows)
    assert [row["name"] for row in result[field]] == [row["name"] for row in rows[:len(result[field])]]
    assert result["next_offset"] == 17 + len(result[field])
    assert len(json.dumps(result, ensure_ascii=False, separators=(",", ":"))) <= TOOL_RESULT_MAX_CHARS


def test_memory_reads_deduplicate_the_query_with_its_effective_scope_and_limit(platform):
    provider = Provider([
        {"tool": "recall_memory", "arguments": arguments}
        for arguments in [
            {"question": "water reserve"},
            {"question": "food"},
            {"question": " WATER   RESERVE ", "scope": "all", "limit": 8},
            {"question": "water reserve", "scope": "long_term"},
            {"question": "water reserve", "limit": 2},
        ]
    ] + [{"intent_type": "wait", "reason": "The relevant memories were checked."}])
    turn = AgentEngine(platform, provider, max_iterations=6).run(role="agent_decision", actor_id="su_wu")
    results = [step["model_result"] for step in turn.transcript if step["step"] == "tool"]
    assert turn.result["status"] == "wait"
    assert [item["status"] for item in results] == ["ok", "ok", "rejected", "ok", "ok"]
    assert results[1]["question"] == "food"
    assert results[2]["failed_check"] == "repeated_read"


@pytest.mark.parametrize("read_budget", [0, 1])
def test_prompt_and_native_tools_share_the_remaining_read_budget(platform, read_budget):
    reads = [{"tool": "observe_nearby", "arguments": {}}] if read_budget else []
    provider = Provider(reads + [{"intent_type": "wait", "reason": "No further evidence is needed."}])
    turn = AgentEngine(platform, provider, max_read_tool_calls=read_budget).run(role="agent_decision", actor_id="su_wu")
    assert turn.result["status"] == "wait"
    for index, (messages, tools) in enumerate(provider.requests):
        tool_section = messages[1]["content"].split("<allowed_intents_and_tools>")[1].split("</allowed_intents_and_tools>")[0]
        listed = {line.strip().removeprefix("- ") for line in tool_section.strip().splitlines()}
        assert listed == {tool["function"]["name"] for tool in tools}
        assert ("observe_nearby" in listed) == (index < read_budget)
        assert "wait" in listed
    assert "observe_nearby" in {tool["name"] for tool in turn.initial_context["tools"]}


@pytest.mark.parametrize("arguments", [{}, "{}"])
def test_explicit_empty_tool_arguments_ignore_envelope_fields(arguments):
    reply = {"name": "wait", "arguments": arguments, "_meta": {"trace": "one"}, "unexpected": 1}
    assert parse_tool_batch(reply, exchange=1) == [("wait", {}, None)]
    flattened = {"tool": "inspect_entity", "entity": "village_food", "meta": {"trace": "two"}}
    assert parse_tool_batch(flattened, exchange=2) == [("inspect_entity", {"entity": "village_food"}, None)]


def _capture_chat_requests(monkeypatch, responses):
    posted = []
    scripted = iter(responses)

    def fake_post(url, *, json, **kwargs):
        posted.append(json)
        status, message = next(scripted)
        return httpx.Response(status, request=httpx.Request("POST", url), json={"choices": [{"message": message}]})

    monkeypatch.setattr("sim2.infra.models.gateway.httpx.post", fake_post)
    return posted


@pytest.mark.parametrize("adapter", ["beam", "deepseek"])
def test_native_continuation_replays_wire_contract_over_http(platform, monkeypatch, adapter):
    calls = [
        {"id": "look", "type": "function", "function": {"name": "observe_nearby", "arguments": "{}"}},
        {"id": "inspect", "type": "function", "function": {"name": "inspect_entity", "arguments": '{"entity":"village_food"}'}},
    ]
    posted = _capture_chat_requests(monkeypatch, [
        (200, {
            "tool_calls": calls, "content": "Check the reserve.",
            "reasoning_content": "opaque continuation sample", "_meta": {"trace": "ignored"},
        }),
        (200, {"content": '{"intent_type":"wait","reason":"No change is needed."}'}),
    ])
    extra = {"thinking": {"type": "enabled"}} if adapter == "deepseek" else {}
    provider = OpenAICompatibleProvider(ProviderConfig(
        "test", "openai_compatible", "https://example.invalid", "test", adapter=adapter, extra_body=extra,
    ))
    turn = AgentEngine(platform, provider).run(role="agent_decision", actor_id="su_wu")
    assert turn.result["status"] == "wait"
    assert len(posted) == 2
    messages = posted[1]["messages"]
    index = next(i for i, message in enumerate(messages) if message["role"] == "assistant")
    replay, first_result, second_result = messages[index:index + 3]
    expected = {"role": "assistant", "content": "Check the reserve."}
    if adapter == "deepseek":
        expected["reasoning_content"] = "opaque continuation sample"
        assert "tool_choice" not in posted[1]
    assert {key: value for key, value in replay.items() if key != "tool_calls"} == expected
    assert [item["id"] for item in replay["tool_calls"]] == ["look", "inspect"]
    assert all(isinstance(item["function"]["arguments"], str) for item in replay["tool_calls"])
    assert [json.loads(item["function"]["arguments"]) for item in replay["tool_calls"]] == [
        {}, {"entity": "village_food"}
    ]
    assert [first_result["tool_call_id"], second_result["tool_call_id"]] == ["look", "inspect"]
    for result in (first_result, second_result):
        assert set(result) == {"role", "tool_call_id", "content"}
        assert isinstance(json.loads(result["content"]), dict)
    assert "opaque continuation sample" not in json.dumps(turn.transcript)
    assert turn.context_metrics[1]["request_total_tokens_est"] == provider._payload_budget(posted[1])["request_total_tokens_est"]


def test_protocol_retry_keeps_downgraded_history_and_prompt_calls(platform, monkeypatch):
    posted = _capture_chat_requests(monkeypatch, [
        (200, {"tool_calls": [
            {"id": "look", "type": "function", "function": {"name": "observe_nearby", "arguments": "{}"}},
        ]}),
        (400, {}),
        (400, {}),
        (200, {"content": "malformed"}),
        (200, {"content": '{"tool_calls":[{"id":"text-only","name":"inspect_entity","arguments":{"entity":"village_food"}}]}'}),
        (200, {"content": '{"intent_type":"wait","reason":"No change is needed."}'}),
    ])
    provider = OpenAICompatibleProvider(ProviderConfig(
        "test", "openai_compatible", "https://example.invalid", "test",
    ))
    turn = AgentEngine(platform, provider).run(role="agent_decision", actor_id="su_wu")
    assert turn.result["status"] == "wait"
    assert len(posted) == 6
    assert "tools" in posted[1]
    assert "tools" not in posted[2]
    assert "response_format" in posted[2]
    assert "response_format" not in posted[3]
    assert posted[3] == posted[4]
    fallback = posted[4]["messages"]
    assert all(message["role"] != "tool" and "tool_calls" not in message for message in fallback)
    assert any(message["content"].startswith("Tool result for look: ") for message in fallback if message["role"] == "user")
    assert any("<decision>" in message["content"] for message in fallback if message["role"] == "user")
    assert [message["tool_call_id"] for message in posted[5]["messages"] if message["role"] == "tool"] == ["look"]
    assert any(message["content"].startswith("Tool results: ") for message in posted[5]["messages"] if message["role"] == "user")


def test_cache_rate_uses_only_prompt_tokens_with_a_reported_hit_count(platform):
    llm = platform.store.repositories.llm
    for usage in (
        {"prompt_tokens": 200},
        {"prompt_tokens": 100, "prompt_cache_hit_tokens": 50, "cached_tokens": 0},
        {"prompt_tokens": 100, "prompt_tokens_details": {"cached_tokens": 0}},
        {"prompt_cache_hit_tokens": 40, "prompt_cache_miss_tokens": 60},
    ):
        llm.append_llm_call("su_wu", "agent_decision", "decision", 1, "digest", {}, "response", usage=usage)
    stats = llm.llm_cache_metrics()
    assert stats["provider_usage_calls"] == 4
    assert stats["provider_cache_measured_calls"] == 3
    assert stats["prompt_tokens"] == 500
    assert stats["provider_cache_prompt_tokens"] == 300
    assert stats["cached_tokens"] == 90
    assert stats["provider_cache_hit_rate"] == 0.3


def test_builder_drops_old_exchanges_before_exceeding_window():
    class TightBuilder(Provider):
        def completion_budget(self, *, system, context, tools, messages):
            return {"request_total_tokens_est": len(messages), "context_window_tokens": 4}

    provider = TightBuilder([
        {"tool": "submit_world_template", "digest": "first"},
        {"tool": "submit_world_template", "digest": "second"},
        {"tool": "submit_world_template", "digest": "third"},
    ])
    with pytest.raises(WorldBuilderError, match="iteration limit"):
        WorldBuilderService(provider, max_iterations=3).build("A small tide station")
    messages = provider.requests[-1][0]
    assert "A small tide station" in messages[1]["content"]
    assert '"second"' in messages[2]["content"]
    assert "not_exact_validated_template" in messages[3]["content"]
    assert all('"first"' not in m["content"] for m in messages)
