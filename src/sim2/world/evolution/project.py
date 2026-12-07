"""Configuration and receipt semantics for Agent projects."""

from __future__ import annotations

from typing import Any

from jsonschema import Draft202012Validator

from ..visibility import public_event

PROJECT_TOOL = "manage_project"
BEHAVIOR_RECEIPT = "behavior.completed"
_EVENT = {"type": "string", "pattern": r"^[a-zA-Z][a-zA-Z0-9_-]*(?:[.:][a-zA-Z0-9_-]+)*$(?![\s\S])", "maxLength": 128}
_PATH = {"type": "string", "pattern": r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*$(?![\s\S])", "maxLength": 80}
_LIMITS = {"max_steps": (4, 8), "max_minutes": (1440, 43200), "max_projects": (3, 8)}
PROJECT_PROFILE_SCHEMA = {
    "type": "object",
    "required": ["scope", "receipts"],
    "additionalProperties": False,
    "properties": {
        "scope": {"enum": ["actor", "world"]},
        "receipts": {
            "type": "object", "minProperties": 1, "maxProperties": 24, "propertyNames": _EVENT,
            "additionalProperties": {"type": "array", "maxItems": 12, "items": _PATH},
        },
        **{key: {"type": "integer", "minimum": 1, "maximum": maximum, "default": default}
           for key, (default, maximum) in _LIMITS.items()},
        "urgent_within": {"type": "integer", "minimum": 1, "maximum": _LIMITS["max_minutes"][1],
                         "description": "Must be within the project duration (max_minutes)."},
        "important_at": {"type": "number", "exclusiveMinimum": 0, "maximum": 1, "default": 0.65},
        "review_task": {**_EVENT, "maxLength": 64},
        "review_delay": {"type": "integer", "minimum": 1, "maximum": 1440, "default": 1},
        "wake_on": {"type": "array", "maxItems": 16, "items": _EVENT,
                    "description": "Every event must be listed in receipts."},
        "public": {"type": "boolean"},
    },
    "dependentRequired": {"review_delay": ["review_task"]},
    "allOf": [
        {"if": {"required": ["review_task"]}, "then": {"properties": {"scope": {"const": "world"}}}},
        {"if": {"required": ["wake_on"], "properties": {"wake_on": {"minItems": 1}}},
         "then": {"required": ["review_task"]}},
    ],
}
_PROJECT_PROFILE = Draft202012Validator(PROJECT_PROFILE_SCHEMA)


def public_receipt(event_type: str, data: dict[str, Any]) -> bool:
    return not event_type.startswith("project.") and public_event({**data, "event_type": event_type})


def project_milestones(project: dict) -> list[dict]:
    completed = project["completed"]
    return [{**completed[-1], "label": project["title"]}] if project["status"] == "completed" and completed else []


def normalize_project_profile(value: Any) -> dict[str, Any]:
    error = next(_PROJECT_PROFILE.iter_errors(value), None)
    if error:
        path = ".".join(["planning", *map(str, error.absolute_path)])
        raise ValueError(f"{path}: {error.message}")
    receipts = value["receipts"]
    if any(not public_receipt(event, {}) for event in receipts):
        raise ValueError("planning.receipts must contain public non-project events")
    result = {**value, "receipts": {event: list(dict.fromkeys(paths)) for event, paths in receipts.items()}}
    for key, (default, _) in _LIMITS.items():
        result[key] = int(value.get(key, default))
    urgent = int(value.get("urgent_within", min(60, max(1, result["max_minutes"] // 4))))
    if urgent > result["max_minutes"]:
        raise ValueError("planning.urgent_within must be within the configured project duration")
    result["urgent_within"] = urgent
    threshold = value.get("important_at", PROJECT_PROFILE_SCHEMA["properties"]["important_at"]["default"])
    if not 0 < threshold <= 1:
        raise ValueError("planning.important_at must be greater than zero and at most one")
    result["important_at"] = threshold
    wake = value.get("wake_on", [])
    if any(event not in receipts for event in wake):
        raise ValueError("planning.wake_on must list authorized receipt types")
    result["wake_on"] = list(dict.fromkeys(wake))
    if "review_task" in value:
        result["review_delay"] = int(value.get("review_delay", PROJECT_PROFILE_SCHEMA["properties"]["review_delay"]["default"]))
    return result
