from __future__ import annotations

import copy
import json
import re
from typing import Any
from uuid import uuid4

from ...infra.models.tool_schema import validate_arguments
from ...world.agent_tools import TOOL_DEFINITIONS
from ...world.schema_text import concise_schema, concise_text


def describe_tools(allowed_names: list[str] | set[str], *,
                   agenda_review: bool = False, world_reads: list[str] | tuple[str, ...] = ()) -> list[dict[str, Any]]:
    """Return compact, human-readable descriptions used in AgentView.

    A bounded interaction session only needs the tools that can answer that
    interaction.  Filtering here keeps the function schema and the prose
    view aligned, instead of asking the model to ignore unrelated tools.
    """

    return [
        _describe_tool(name, agenda_review=agenda_review, public_world=name in world_reads)
        for name in allowed_names if name in TOOL_DEFINITIONS
    ]


def _describe_tool(name: str, *, agenda_review: bool, public_world: bool) -> dict[str, Any]:
    """Return a role-scoped tool view instead of exposing invalid choices."""

    definition = copy.deepcopy(TOOL_DEFINITIONS[name])
    if name == "wait" and not agenda_review:
        definition["parameters"]["properties"].pop("assessment", None)
    if name == "preview_behavior" and public_world:
        definition["purpose"] = "Read one registered world behavior definition by exact name or selector."
        definition["parameters"]["properties"] = {
            "choice": {"type": "string", "description": "Exact behavior name or selector from the world index or this tool."},
        }
    if name == "propose_entity":
        definition["purpose"] = "Propose a person, place, faction, object, or empty resource node needed by the verified storyline. Do not create stocked resources as a reward."
        definition["parameters"]["properties"]["state"]["description"] = "Initial structural state. A location must include non-empty routes naming existing locations and may include positive route_distances; Platform creates reciprocal links atomically. For an agent, include role, ultimate_goal, initial_bt_ids, capabilities, needs, inventory, and initial_state with a visible location and status. A positive resource quantity must come from a validated behavior result."
    if name == "propose_world_change":
        definition["purpose"] = "Propose a rule, relationship, route, faction change or event."
        change_type = definition["parameters"]["properties"]["change_type"]
        change_type["enum"] = ["rule", "relationship", "route", "faction", "event"]
        change_type["description"] = "One of rule, relationship, route, faction or event."
        definition["parameters"]["properties"].pop("property", None)
        definition["parameters"]["properties"].pop("value", None)
    definition["purpose"] = concise_text(definition["purpose"])
    definition["parameters"] = concise_schema(definition["parameters"])
    if name == "propose_entity":
        definition["parameters"]["properties"]["state"]["description"] = (
            "Place: existing routes, distance, public, safe. Resident: role, goal, initial_bt_ids, optional routine_bt_id."
        )
    if name == "propose_story_beat":
        props = definition["parameters"]["properties"]
        props["unlock_choices"]["description"] = "Exact executable follow-ups; do not invent a behavior."
        props["audience"]["description"] = "Exact audience names from audience_candidates."
        props["fact"]["description"] = "Verified fact for the audience."
        props["research_source"]["description"] = "Optional exact research source."
    return {"name": name, **definition, "input": definition["parameters"]}


def tool_schemas(allowed_names: list[str] | set[str], *,
                          agenda_review: bool = False, world_reads: list[str] | tuple[str, ...] = ()) -> list[dict[str, Any]]:
    """Return OpenAI-compatible function schemas for providers that support them."""

    return model_tool_schemas(describe_tools(allowed_names, agenda_review=agenda_review, world_reads=world_reads))


def model_tool_schemas(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": tool["name"],
                "description": tool["purpose"],
                "parameters": tool["parameters"],
            },
        }
        for tool in tools
    ]


def validate_tool_arguments(name: str, arguments: dict[str, Any]) -> list[str]:
    definition = TOOL_DEFINITIONS.get(name)
    return validate_arguments(definition["parameters"], arguments) if definition else ["unknown tool"]
