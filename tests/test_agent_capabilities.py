from __future__ import annotations

from sim2.bridge.prompts.renderer import render_context
from sim2.world.evolution.agent_roles import (
    execution_mode,
    role_has_workflow,
    role_tools,
    workflow_actor_ids,
    workflow_context_chars,
    workflow_instance,
    workflow_prompt_profile,
    workflow_prompt_sections,
    workflow_role,
    workflow_view,
)
from sim2.world.evolution.config import normalize_evolution_config


def _capabilities() -> dict:
    return normalize_evolution_config({
        "agent_roles": {
            "atlas": {
                "profile": "structure",
                "objective": "Add the smallest executable world capability.",
                "view": "world",
                "prompt_profile": "structure",
                "max_context_chars": 24000,
                "tools": ["propose_entity", "wait"],
            },
            "herald": {
                "profile": "narrative",
                "objective": "Continue the narrative from validated receipts.",
                "view": "narrative",
                "prompt_profile": "narrative",
                "prompt_sections": ["protocol", "world_state", "narrative", "session"],
                "source_policy": "eligible_story_event",
                "tools": ["propose_story_beat", "wait"],
            },
            "compass": {
                "profile": "planning",
                "objective": "Select one evidence-backed development direction.",
                "view": "world",
                "prompt_profile": "planning",
                "tools": ["submit_growth_plan"],
            },
        },
    })


def test_capabilities_resolve_from_configuration_not_role_names() -> None:
    config = _capabilities()

    assert workflow_role(config, "structure") == "atlas"
    assert workflow_role(config, "narrative") == "herald"
    assert workflow_role(config, "planning") == "compass"
    assert workflow_actor_ids(config, "planning", "structure", "narrative") == {
        "atlas", "herald", "compass",
    }
    assert workflow_instance(config, "atlas") == "atlas"
    assert execution_mode(config, "atlas") == "service"
    assert workflow_view(config, "atlas") == "world"
    assert workflow_view(config, "herald") == "narrative"
    assert workflow_prompt_profile(config, "compass") == "planning"
    assert workflow_prompt_sections(config, "herald") == ["protocol", "world_state", "narrative", "session"]
    assert workflow_context_chars(config, "atlas") == 24000
    assert role_tools(config, "atlas") == ["propose_entity", "wait"]
    assert role_has_workflow(config, "atlas", "structure")
    assert not role_has_workflow(config, "atlas", "narrative")


def test_prompt_composition_follows_the_declared_capability_profile() -> None:
    config = _capabilities()
    role = "herald"
    prompt = render_context({
        "role": role,
        "prompt_profile": workflow_prompt_profile(config, role),
        "prompt_sections": workflow_prompt_sections(config, role),
        "validated_source": {"summary": "A verified storehouse receipt."},
        "audience_candidates": [{"name": "Mira", "executable_behaviors": []}],
    }, "Continue from the verified receipt.")

    assert "<validated_source>" in prompt
    assert "<audience_candidates>" in prompt
    assert "<world_index>" not in prompt


def test_prompt_section_order_comes_from_the_role_declaration() -> None:
    context = {
        "role": "herald",
        "prompt_profile": "narrative",
        "prompt_sections": ["session", "protocol"],
        "prompt_protocol": ["Submit one grounded continuation."],
        "world_time": {"minute": 12, "label": "day 1, 00:12"},
    }

    prompt = render_context(context, "Continue the narrative.")

    assert prompt.index("<decision>") < prompt.index("<protocol>")


def test_two_roles_can_offer_the_same_capability_with_different_ids() -> None:
    config = normalize_evolution_config({
        "agent_roles": {
            "north_builder": {
                "profile": "structure", "default": True, "objective": "Build in the north.",
                "tools": ["wait"],
            },
            "south_builder": {
                "profile": "structure", "objective": "Build in the south.",
                "tools": ["wait"],
            },
        },
    })

    assert workflow_instance(config, "north_builder") == "north_builder"
    assert workflow_instance(config, "south_builder") == "south_builder"
    assert role_has_workflow(config, "north_builder", "structure")
    assert role_has_workflow(config, "south_builder", "structure")
    assert workflow_role(config, "structure") == "north_builder"
    assert workflow_actor_ids(config, "structure") == {"north_builder", "south_builder"}
    assert not role_has_workflow(config, "structure", "structure")


def test_event_role_named_like_a_capability_keeps_its_own_tools() -> None:
    config = normalize_evolution_config({
        "agent_roles": {"structure": {
            "objective": "Check the received quantity.",
            "tasks": {"check": {
                "objective": "Verify a shipment.", "completion": "Classify the receipt.",
                "events": ["test.received"], "inputs": {"source": {"units": "integer"}},
                "outputs": {"received": {"description": "Stock arrived.", "when": "source.units > 0"}},
            }},
        }},
    })
    assert workflow_instance(config, "structure") == "structure"
    assert workflow_role(config, "structure") is None
    assert not role_has_workflow(config, "structure", "structure")
    assert role_tools(config, "structure", "check") == ["submit_role_result"]


def test_model_receives_the_registered_roles_protocol_and_rules(tmp_path) -> None:
    from contextlib import closing
    from pathlib import Path

    from sim2.bridge.agent import AgentBridge
    from sim2.platform.instances.service import create_instance
    from sim2.platform.runtime import Platform

    class Wait:
        def complete_json(self, *, system, context):
            assert "Check the south reach first." in context
            assert "Use the south survey rules." in context
            assert "Check the north reach first." not in context
            return {"intent_type": "wait", "reason": "The survey identified no missing capability."}

    world = Path(__file__).parents[1] / "worlds" / "three_lanterns_town"
    with closing(Platform(create_instance(world, "role-prompt-selection", tmp_path))) as platform:
        repo = platform.store.repositories
        config = normalize_evolution_config({"agent_roles": {
            "north_builder": {"profile": "structure", "default": True, "objective": "Survey the north.", "tools": ["wait"]},
            "south_builder": {"profile": "structure", "objective": "Survey the south.", "tools": ["wait"]},
        }})
        with platform.store.transaction():
            repo.metadata.set("evolution", config)
            repo.memory.put_prompt("agent", {"protocol": {
                "north_builder": ["Check the north reach first."],
                "south_builder": ["Check the south reach first."],
            }, "role_platform_rules": {"south_builder": ["Use the south survey rules."]}})
        turn = AgentBridge(platform, Wait()).run(role="south_builder", actor_id="south_builder")

    assert turn.result["status"] == "wait", turn.result
    assert turn.initial_context["registered_role"] == "south_builder"
