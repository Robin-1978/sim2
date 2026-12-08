from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from sim2.bridge.simulation.runner import run_simulation
from sim2.bridge.agent import AgentBridge
from sim2.platform.instances.service import create_instance
from sim2.world.evolution.config import normalize_evolution_config
from sim2.platform.runtime import Platform


WORLD = Path(__file__).resolve().parents[1] / "worlds" / "three_lanterns_town"


def role_config() -> dict:
    return {
        "agent_roles": {
            "freight_auditor": {
                "objective": "Verify deliveries against their committed quantities.",
                "tasks": {
                    "review_delivery": {
                        "objective": "Determine whether this freight delivery met its commitment.",
                        "completion": "Classify this exact receipt by comparing delivered and promised units.",
                        "events": ["freight.delivered"],
                        "inputs": {"source": {"delivered": "integer", "promised": "integer"}},
                        "history_limit": 2,
                        "outputs": {
                            "balance": {"description": "The commitment was met.", "when": "source.delivered >= source.promised"},
                            "shortage": {"description": "The delivery fell short.", "when": "source.delivered < source.promised"},
                        },
                    },
                },
            },
            "route_clerk": {
                "objective": "Acknowledge verified freight classifications.",
                "tasks": {
                    "file_review": {
                        "objective": "File the freight audit.",
                        "completion": "Use the verified freight classification.",
                        "events": ["role.result.freight_auditor.review_delivery"],
                        "inputs": {"source": {"choice": "string", "source_event_id": "integer"}},
                        "outputs": {
                            "stow": {"description": "File a balanced delivery.", "when": 'source.choice == "balance"'},
                            "escalate": {"description": "Register a shortage.", "when": 'source.choice == "shortage"'},
                        },
                    },
                },
            },
        },
    }


@pytest.fixture
def platform(tmp_path: Path):
    package = tmp_path / "package"
    shutil.copytree(WORLD, package)
    (package / "evolution.yaml").write_text(yaml.safe_dump(role_config()), encoding="utf-8")
    world = Platform(create_instance(package, "configured-roles", tmp_path / "runtime"))
    try:
        yield world
    finally:
        world.close()


def submit(choice: str, event: int) -> dict:
    return {"intent_type": "submit_role_result", "choice": choice, "source_event_id": event}


class Native:
    def __init__(self, source: int):
        self.source = source
        self.requests = []

    def complete_json(self, *, system, context, tools, messages, role):
        self.requests.append((context, tools, messages, role))
        names = [tool["function"]["name"] for tool in tools]
        assert names == ["read_role_history", "submit_role_result"]
        if len(self.requests) == 1:
            assert '"delivered": 8' in context and '"promised": 10' in context
            assert '"shortage":' in context and '"balance":' not in context
            name, args = "read_role_history", {}
        else:
            assert any("receipts" in row.get("content", "") for row in messages if row["role"] == "tool")
            name, args = "submit_role_result", {"choice": "shortage", "source_event_id": self.source}
        return {"tool_calls": [{"id": f"call-{len(self.requests)}", "type": "function",
                                "function": {"name": name, "arguments": json.dumps(args)}}]}


class Json:
    def __init__(self, choices):
        self.choices = iter(choices)
        self.prompts = []

    def complete_json(self, *, system, context):
        self.prompts.append(context)
        return next(self.choices)


def test_event_wakes_new_roles_and_chains_through_platform(platform):
    # Previous private evidence must stay outside both the input and tool output.
    platform.inject_event("freight.delivered", {"delivered": 999, "promised": 10, "audience": ["private"]})
    source = platform.inject_event("freight.delivered", {"delivered": 8, "promised": 10, "extra": "PRIVATE_EXTRA"})["event_id"]
    auditor = Native(source)

    class Clerk:
        def complete_json(self, *, system, context):
            assert '"choice": "shortage"' in context
            events = platform.store.repositories.events.recent_events_by_types(["role.result.freight_auditor.review_delivery"])
            return submit("escalate", events[0]["event_id"])

    turns = []
    report = run_simulation(platform, 3, providers={"freight_auditor": auditor, "route_clerk": Clerk()},
                          turn_observer=lambda turn, _: turns.append(turn))
    assert report.configured_sessions == {"freight_auditor": 1, "route_clerk": 1}
    assert report.reflections == 0 and report.rejected_turns == 0
    assert len(auditor.requests) == 2
    assert [metric["cache_snapshot_reused"] for metric in turns[0].context_metrics] == [False, True]
    assert auditor.requests[1][2][0:2] == auditor.requests[0][2][0:2]
    assert all("999" not in str(messages) and "PRIVATE_EXTRA" not in str(messages)
               for _, _, messages, _ in auditor.requests)
    assert [turn.result["choice"] for turn in turns] == ["shortage", "escalate"]
    auditor_id = turns[0].result["event_id"]
    clerk_result = platform.store.repositories.events.events_by_ids([turns[1].result["event_id"]])[0]
    assert clerk_result["source_event_id"] == auditor_id


def test_missing_input_ends_without_model_and_bad_output_is_rejected(platform):
    invalid = platform.inject_event("freight.delivered", {"delivered": "8"})["event_id"]
    source = platform.inject_event("freight.delivered", {"delivered": 8, "promised": 10})["event_id"]
    provider = Json([
        submit("shortage", source + 1),
        submit("balance", source),
        {**submit("shortage", source), "world_property": "forged"},
        submit("shortage", source),
    ])
    turns = []
    run_simulation(platform, 1, providers={"freight_auditor": provider}, turn_observer=lambda turn, _: turns.append(turn))
    missing, completed = turns
    assert missing.iterations == 0 and missing.result["failed_check"] == "role_input"
    assert platform.store.repositories.evolution.get_task(f"role:freight_auditor:review_delivery:{invalid}")["status"] == "completed"
    assert completed.result["choice"] == "shortage"
    assert [item["result"].get("failed_check") for item in completed.transcript if item["step"] == "intent"] == [
        "role_source", "role_choice", "role_output_schema", None,
    ]
    assert len(provider.prompts) == 4
    assert "PRIVATE_EXTRA" not in provider.prompts[0]


def test_budget_and_duplicate_result_never_submit_twice(platform):
    source = platform.inject_event("freight.delivered", {"delivered": 8, "promised": 10})["event_id"]
    task_id = f"role:freight_auditor:review_delivery:{source}"
    platform.claim_evolution_task(task_id)
    provider = Json([submit("shortage", source)])
    engine = AgentBridge(platform, provider)
    engine._context_limits = lambda role: (200, None)
    args = {"role": "freight_auditor", "actor_id": "freight_auditor", "task_type": "review_delivery",
            "source_event_id": source, "evolution_task_id": task_id}
    blocked = engine.run(**args)
    assert blocked.result["failed_check"] == "context_budget" and not provider.prompts
    first = AgentBridge(platform, provider).run(**args)
    replay = platform.submit_configured_role("freight_auditor", "review_delivery", task_id, source, "shortage", {})
    assert first.result == replay
    assert len(platform.store.repositories.events.recent_events_by_types(["role.result.freight_auditor.review_delivery"])) == 1


def test_rejects_undeclared_fields_and_result_cycles():
    config = role_config()
    task = config["agent_roles"]["freight_auditor"]["tasks"]["review_delivery"]
    task["outputs"]["balance"]["when"] = "world.unavailable > 1"
    with pytest.raises(ValueError, match="undeclared fields"):
        normalize_evolution_config(config)
    task["outputs"]["balance"].pop("when")
    task["events"] = ["role.result.route_clerk.file_review"]
    with pytest.raises(ValueError, match="cycle"):
        normalize_evolution_config(config)


def test_retired_role_map_is_rejected_in_authoring_and_saved_instances(platform):
    retired = {"roles": {"god": True}}
    with pytest.raises(ValueError, match="evolution.roles is retired"):
        normalize_evolution_config(retired)
    with platform.store.transaction():
        platform.store.repositories.metadata.set("evolution", retired)
    with pytest.raises(ValueError, match="Create a new instance"):
        Platform(platform.store.db_path)


def test_configured_role_keeps_its_id_and_uses_the_configured_objective(platform):
    from sim2.world.evolution.agent_roles import bind_workflow_providers, runtime_provider_roles

    metadata = platform.store.repositories.metadata
    config = normalize_evolution_config({
        "agent_roles": {
            "town_residents": {"profile": "decision", "objective": "Protect the town water reserve.", "tools": ["wait"]},
            "water_review": {"profile": "reflection", "objective": "Check the causes of recent water use.", "tools": ["wait"]},
        },
    })
    with platform.store.transaction():
        metadata.set("evolution", config)
    assert runtime_provider_roles(config) == ("town_residents", "water_review")
    provider = Json([{"intent_type": "wait", "reason": "Review supplies."}])
    assert bind_workflow_providers(config, {"agent_decision": object(), "town_residents": provider}) == {
        "town_residents": provider,
    }
    assert bind_workflow_providers(config, {"agent_decision": provider}) == {}
    turn = AgentBridge(platform, provider).run(role="town_residents", actor_id="mei_lan")
    assert turn.result["status"] == "wait"
    assert '"name": "town_residents"' in provider.prompts[0]
    assert "Protect the town water reserve." in provider.prompts[0]
    assert "让三灯镇在旱季结束前保持水源与秩序" in provider.prompts[0]
    assert [tool["name"] for tool in turn.initial_context["tools"]] == ["wait"]


def test_world_with_no_roles_stays_offline(platform, monkeypatch):
    from sim2.infra.models.gateway import LLMRouter
    from sim2.world.evolution.agent_roles import runtime_provider_roles

    config = normalize_evolution_config({"agent_roles": {}})
    with platform.store.transaction():
        platform.store.repositories.metadata.set("evolution", config)
    assert runtime_provider_roles(config) == ()
    monkeypatch.setattr(LLMRouter, "from_default_config", lambda: pytest.fail("no router required"))
    report = run_simulation(platform, 2)
    assert report.end_minute - report.start_minute == 2
    assert not report.configured_sessions and report.decisions == 0


def test_changed_world_evidence_invalidates_even_an_unchanged_choice(platform):
    metadata = platform.store.repositories.metadata
    with platform.store.transaction():
        config = metadata.get("evolution")
        task = config["agent_roles"]["freight_auditor"]["tasks"]["review_delivery"]
        task["inputs"]["world"] = {"available_reserve": "integer"}
        metadata.set("evolution", config)
        metadata.set("world_properties", {**metadata.world_properties(), "available_reserve": 3})
    source = platform.inject_event("freight.delivered", {"delivered": 8, "promised": 10})["event_id"]

    class ConcurrentChange:
        def complete_json(self, *, system, context):
            assert '"available_reserve": 3' in context
            with platform.store.transaction():
                metadata.set("world_properties", {**metadata.world_properties(), "available_reserve": 7})
            return submit("shortage", source)

    turns = []
    run_simulation(platform, 1, providers={"freight_auditor": ConcurrentChange()}, turn_observer=lambda turn, _: turns.append(turn))
    assert turns[0].iterations == 1 and turns[0].result["failed_check"] == "stale_role_evidence"
    assert not platform.store.repositories.events.recent_events_by_types(["role.result.freight_auditor.review_delivery"])



@pytest.mark.parametrize("explicit", [True, False])
def test_world_change_grant_cannot_bypass_property_settlement(platform, explicit):
    from sim2.bridge.intent_gateway import AgentIntentGateway

    metadata = platform.store.repositories.metadata
    declaration = {"profile": "decision", "objective": "Propose evidence-backed improvements.",
                   "tools": ["propose_world_change"]}
    with platform.store.transaction():
        metadata.set("evolution", normalize_evolution_config({"agent_roles": {"quartermaster": declaration}}))
    before = metadata.world_properties()
    key, value = next((key, value) for key, value in before.items() if type(value) in (int, float))
    response = {"change_type": "world_property", "summary": "Change this balance immediately.",
                "property": key, "value": value + 1}
    if explicit:
        response["intent_type"] = "propose_world_change"
    result = AgentIntentGateway(platform).submit("quartermaster", "mei_lan", response)
    assert result["failed_check"] == "agent_direct_property_change"
    assert metadata.world_properties() == before


def test_role_can_grant_world_queries_and_narrow_them_per_task(platform):
    from sim2.bridge.tool_executor import AgentToolExecutor

    metadata = platform.store.repositories.metadata
    declaration = {"profile": "decision", "objective": "Verify recorded supplies.",
                   "tools": ["wait", "query_history", "query_world_index"],
                   "task_tools": {"local_review": ["wait"]}}
    with platform.store.transaction():
        metadata.set("evolution", normalize_evolution_config({"agent_roles": {"quartermaster": declaration}}))
    platform.inject_event("supply.received", {"summary": "public delivery", "visibility": "public"})
    platform.inject_event("supply.received", {"summary": "private adjustment", "audience": ["someone_else"]})
    role = "quartermaster"
    executor = AgentToolExecutor(platform, role=role, actor_id="mei_lan")
    assert executor.execute("query_world_index", {"limit": 1})["status"] == "ok"
    assert executor.execute("query_history", {"event_type": "supply.received"})["failed_check"] == "history_scope"

    with platform.store.transaction():
        declaration["world_read_tools"] = ["query_history"]
        metadata.set("evolution", normalize_evolution_config({"agent_roles": {role: declaration}}))
    result = executor.execute("query_history", {"event_type": "supply.received"})
    assert result["status"] == "ok"
    assert "public delivery" in json.dumps(result)
    assert "private adjustment" not in json.dumps(result)
    narrowed = AgentToolExecutor(platform, role=role, actor_id="mei_lan", task_type="local_review")
    assert narrowed.execute("query_history")["status"] == "rejected"
    model = Json([{"intent_type": "wait", "reason": "No movement is needed."}])
    turn = AgentBridge(platform, model).run(role=role, actor_id="mei_lan", task_type="local_review")
    assert [item["name"] for item in turn.initial_context["tools"]] == ["wait"]

    with platform.store.transaction():
        declaration.pop("world_read_tools")
        declaration["tools"] = ["wait"]
        metadata.set("evolution", normalize_evolution_config({"agent_roles": {role: declaration}}))
    assert executor.execute("query_world_index")["status"] == "rejected"
    with platform.store.transaction():
        declaration["task_tools"]["local_review"] = []
        metadata.set("evolution", normalize_evolution_config({"agent_roles": {role: declaration}}))
    silent_model = Json([])
    turn = AgentBridge(platform, silent_model).run(role=role, actor_id="mei_lan", task_type="local_review")
    assert turn.result == {"status": "skipped", "reason": "no_granted_tools"}
    assert not silent_model.prompts


def test_wake_contract_uses_event_specific_tools(platform):
    role = "season_reviewer"
    config = normalize_evolution_config({
        "agent_roles": {role: {"profile": "structure", "objective": "Review the water records.",
                               "tools": ["query_history", "wait"]}},
        "contracts": {"review": {"tools": ["query_history", "wait"], "result": "Review the verified event.",
                                 "event_overrides": {"rain.measured": {"tools": ["wait"]}}}},
        "wakes": [{"id": "rain_review", "on": "rain.measured", "for": role, "task": "review"}],
    })
    with platform.store.transaction():
        platform.store.repositories.metadata.set("evolution", config)
    event_id = platform.inject_event("rain.measured", {"summary": "Rain was recorded."})["event_id"]
    model = Json([{"intent_type": "wait", "reason": "The report requires no intervention."}])

    turn = AgentBridge(platform, model).run(
        role=role, actor_id=role, task_type="event_group:rain_review", source_event_id=event_id,
    )

    assert turn.result["status"] == "wait"
    assert [tool["name"] for tool in turn.initial_context["tools"]] == ["wait"]
    assert "Review the verified event." in model.prompts[0]


@pytest.mark.parametrize("fields", [{"tools": ["invent_operation"]}, {"tools": ["wait"], "task_tools": {"check": ["query_history"]}},
                                   {"tools": ["wait"], "world_read_tools": ["query_history"]}, {}])
def test_workflow_rejects_implicit_or_invalid_grants(fields):
    with pytest.raises(ValueError, match="tools"):
        normalize_evolution_config({"agent_roles": {"observer": {
            "profile": "decision", "objective": "Observe actual events.", **fields,
        }}})


def test_event_role_can_run_before_tick_with_the_same_submission_path(platform):
    metadata = platform.store.repositories.metadata
    config = role_config()
    config["agent_roles"]["freight_auditor"]["dispatch"] = {"before_tick": True, "max_per_pass": 1}
    with platform.store.transaction():
        metadata.set("evolution", normalize_evolution_config(config))
    minute = metadata.world_minute()
    source = platform.inject_event("freight.delivered", {"delivered": 8, "promised": 10})["event_id"]
    turns = []
    run_simulation(platform, 1, providers={"freight_auditor": Json([submit("shortage", source)])},
                 turn_observer=lambda turn, _: turns.append(turn))
    result, = platform.store.repositories.events.events_by_ids([turns[0].result["event_id"]])
    assert result["world_minute"] == minute
    assert metadata.world_minute() == minute + 1


def test_implicit_proposal_uses_granted_operation_instead_of_workflow(platform):
    from sim2.bridge.intent_gateway import AgentIntentGateway

    roles = {"surveyor": {"profile": "structure", "objective": "Review observed conditions.",
                          "tools": ["propose_world_change", "record_experience", "propose_story_beat"]}}
    with platform.store.transaction():
        platform.store.repositories.metadata.set("evolution", normalize_evolution_config({"agent_roles": roles}))
    gateway = AgentIntentGateway(platform)
    assert gateway._shape_intent_type({"summary": "A receipt was recorded."}, {"propose_story_beat"}) == "propose_story_beat"
    assert gateway._shape_intent_type({"summary": "A receipt was recorded."}, set(roles["surveyor"]["tools"])) is None
    result = gateway.submit("surveyor", "surveyor", {"change_type": "world_property", "summary": "Change the reserve."},
                            allowed_tools=["wait"])
    assert result["status"] == "rejected"


def test_world_builder_permissions_follow_the_configured_role(platform):
    metadata = platform.store.repositories.metadata
    declaration = {
        "profile": "structure",
        "objective": "Register an evidence-backed world capability.",
        "tools": ["propose_definition", "wait"],
    }
    with platform.store.transaction():
        metadata.set("evolution", normalize_evolution_config({"agent_roles": {"surveyor": declaration}}))

    result = platform.submit_definition_proposal(
        "surveyor",
        {
            "definition_type": "action",
            "name": "Post Survey Receipt",
            "definition": {
                "duration": {"minutes": 1},
                "effects": [{"type": "public_event", "event": "survey.receipt_posted", "data": {"summary": "survey complete"}}],
                "success": {"condition": "actor.alive", "result": "receipt posted"},
                "failure": {"condition": "actor.incapacitated", "result": "receipt failed"},
            },
            "followup_behavior": {
                "name": "Post Survey Receipt Behavior",
                "assign_to": ["梅岚"],
                "definition": {
                    "nodes": [{"type": "action", "action_id": "Post Survey Receipt"}],
                    "success_results": ["receipt posted"],
                    "failure_results": ["receipt failed"],
                },
            },
        },
    )

    assert result["status"] == "accepted", result
    memories = platform.store.repositories.memory.list_memories("surveyor")
    assert any(item.get("source_event_id") == result["event_id"] for item in memories)
