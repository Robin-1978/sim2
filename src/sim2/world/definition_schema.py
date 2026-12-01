"""Canonical model-facing schema for dynamic world definitions.

The schema is intentionally independent of any particular world pack.  The
Platform validator remains the authority for semantic checks, while this
module is the one source for the JSON shape shown to God and WorldBuilder.
"""

from __future__ import annotations

from typing import Any

from .definition_compiler import DEFINITION_TYPES, EFFECT_TYPES, PROGRESS_EFFECT_TYPES, SCALAR_PARAMETER_TYPES
from .schema_text import concise_schema


def propose_definition_schema() -> dict[str, Any]:
    """Return a fresh JSON Schema for the declarative definition proposal."""

    definition_properties: dict[str, Any] = {
        "verb": {
            "type": "string",
            "description": "Reuse a generic capability family.",
        },
        "nodes": {
            "type": "array",
            "description": "Reuse registered Actions and behaviors. Add Travel for remote locations.",
            "items": {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "enum": ["action", "behavior", "sequence", "selector", "parallel", "condition", "wait"]},
                    "action_id": {"type": "string", "description": "Exact Action name."},
                    "behavior_id": {"type": "string", "description": "Exact behavior name."},
                    "parameters": {"type": "object", "description": "Pass literals or context.<param>. Bind kind to a listed package literal."},
                    "expression": {"type": "string", "description": "Condition predicate."},
                    "minutes": {"type": "integer", "minimum": 1},
                    "children": {"type": "array", "items": {"type": "object"}},
                },
                "additionalProperties": True,
            },
        },
        "parameters": {
            "type": "object",
            "description": "Numeric quote inputs may declare minimum and maximum.",
            "additionalProperties": {
                "oneOf": [
                    {"type": "string", "enum": sorted(SCALAR_PARAMETER_TYPES)},
                    {"type": "object", "properties": {"type": {"type": "string", "enum": sorted(SCALAR_PARAMETER_TYPES)},
                     "minimum": {"type": "number"}, "maximum": {"type": "number"}}, "required": ["type"]},
                ],
            },
        },
        "duration": {
            "type": "object",
            "description": "Minutes or duration mode.",
        },
        "costs": {
            "type": "object",
            "description": "reserve debits once: {key: {formula, scope: agent/world}}. Read world.* or numeric context.args.*. per_minute: costs.",
        },
        "preconditions": {"type": "array", "items": {"type": "string"}, "description": "Read bound inputs via context.args.<name>."},
        "effects": {"type": "array", "items": {"type": "object", "properties": {"type": {"type": "string", "enum": sorted(EFFECT_TYPES)}}, "additionalProperties": True}, "description": "entity_state_set: entity_id,state,value. public_event: event,data. Example data: {paid: reserved.coin}."},
        "progress_effects": {"type": "array", "items": {"type": "object", "properties": {"type": {"type": "string", "enum": sorted(PROGRESS_EFFECT_TYPES)}}, "additionalProperties": True}, "description": "Actor effects applied each minute."},
        "success": {"type": "object", "description": "Action success: {condition?: machine predicate, result: short label}."},
        "failure": {"type": "object", "description": "Action failure: {condition?: machine predicate, result: short label}."},
        "entry_conditions": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Behavior: durable predicates, e.g. actor.alive; [] if none.",
        },
        "deferred": {
            "type": "boolean",
            "description": "Behavior: register now; expose when entry conditions pass.",
        },
        "success_results": {"type": "array", "items": {"type": "string"}, "description": "Behavior: short result labels."},
        "failure_results": {"type": "array", "items": {"type": "string"}, "description": "Behavior: short failure labels."},
        "summary": {"type": "string"},
        "outcome_events": {"type": "array", "items": {"type": "object", "description": "Behavior: {event_type, summary, wake?: [story|god]}."}},
    }
    schema = {
        "type": "object",
        "properties": {
            "definition_type": {"type": "string", "enum": list(DEFINITION_TYPES)},
            "name": {"type": "string", "description": "Short visible name."},
            "definition": {
                "type": "object",
                "description": "Declarative fields for the selected type; never code or internal IDs.",
                "properties": definition_properties,
                "additionalProperties": True,
            },
            "assign_to": {"type": "array", "items": {"type": "string"}, "description": "For behaviors only. Visible actors able to execute now."},
            "followup_behavior": {
                "type": "object",
                "description": "Required for a new Action: bind one immediately executable behavior.",
                "properties": {
                    "name": {"type": "string", "description": "Visible BT name."},
                    "assign_to": {"type": "array", "items": {"type": "string"}, "description": "Visible character names that can execute the BT now."},
                    "definition": {"type": "object", "description": "Behavior definition whose nodes include the new Action by its exact visible name."},
                },
                "required": ["name", "assign_to", "definition"],
                "additionalProperties": False,
            },
            "followup_recipe": {
                "type": "object",
                "description": "Required when the new Action consumes a recipe; register it atomically.",
                "properties": {
                    "name": {"type": "string", "description": "Visible recipe name."},
                    "definition": {"type": "object", "description": "Recipe definition with duration_minutes, inputs and outputs."},
                },
                "required": ["name", "definition"],
                "additionalProperties": False,
            },
            "evidence": {"type": "string", "description": "Observed result that justifies the definition."},
        },
        "required": ["definition_type", "name", "definition"],
        "additionalProperties": False,
    }
    return concise_schema(schema)

