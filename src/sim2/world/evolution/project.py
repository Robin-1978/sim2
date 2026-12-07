"""Configuration and receipt semantics for Agent projects."""

from __future__ import annotations

import re
from typing import Any

from ..visibility import public_event

PROJECT_TOOL = "manage_project"
BEHAVIOR_RECEIPT = "behavior.completed"
_PATH = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*")
_EVENT = re.compile(r"[a-zA-Z][a-zA-Z0-9_-]*(?:[.:][a-zA-Z0-9_-]+)*")


def public_receipt(event_type: str, data: dict[str, Any]) -> bool:
    return not event_type.startswith("project.") and public_event({**data, "event_type": event_type})


def project_milestones(project: dict) -> list[dict]:
    completed = project["completed"]
    return [{**completed[-1], "label": project["title"]}] if project["status"] == "completed" and completed else []


def normalize_project_profile(value: Any) -> dict[str, Any]:
    fields = {"scope", "receipts", "max_steps", "max_minutes", "max_projects", "urgent_within", "important_at",
              "review_task", "review_delay", "wake_on", "public"}
    if not isinstance(value, dict) or set(value) - fields or value.get("scope") not in ("actor", "world"):
        raise ValueError("planning requires scope actor or world and a receipt policy")
    receipts = value.get("receipts", {})
    if not isinstance(receipts, dict) or not receipts or len(receipts) > 24:
        raise ValueError("planning.receipts requires 1–24 event types")
    for event, paths in receipts.items():
        if (not isinstance(event, str) or len(event) > 128 or not _EVENT.fullmatch(event)
                or not public_receipt(event, {}) or not isinstance(paths, list) or len(paths) > 12
                or any(not isinstance(path, str) or len(path) > 80 or not _PATH.fullmatch(path) for path in paths)):
            raise ValueError("planning.receipts must map authorized events to exact observable fields")
    result = {**value, "receipts": {event: list(dict.fromkeys(paths)) for event, paths in receipts.items()}}
    for key, default, maximum in (("max_steps", 4, 8), ("max_minutes", 1440, 43200), ("max_projects", 3, 8)):
        number = value.get(key, default)
        if type(number) is not int or not 1 <= number <= maximum:
            raise ValueError(f"planning.{key} is outside the supported range")
        result[key] = number
    if type(value.get("public", False)) is not bool:
        raise ValueError("planning.public must be a boolean")
    urgent = value.get("urgent_within", min(60, max(1, result["max_minutes"] // 4)))
    if type(urgent) is not int or not 1 <= urgent <= result["max_minutes"]:
        raise ValueError("planning.urgent_within must be within the configured project duration")
    result["urgent_within"] = urgent
    threshold = value.get("important_at", 0.65)
    if type(threshold) not in (int, float) or not 0 < threshold <= 1:
        raise ValueError("planning.important_at must be greater than zero and at most one")
    result["important_at"] = threshold
    wake = value.get("wake_on", [])
    task = value.get("review_task")
    if (not isinstance(wake, list) or len(wake) > 16 or any(not isinstance(event, str) or event not in receipts for event in wake)
            or ("review_task" in value and (not isinstance(task, str) or not _EVENT.fullmatch(task) or len(task) > 64))
            or (wake and (task is None or value["scope"] != "world"))
            or (task and value["scope"] != "world")):
        raise ValueError("planning.wake_on requires a world review_task and authorized receipt types")
    result["wake_on"] = list(dict.fromkeys(wake))
    delay = value.get("review_delay", 1)
    if type(delay) is not int or not 1 <= delay <= 1440 or ("review_delay" in value and not task):
        raise ValueError("planning.review_delay requires a review task and 1–1440 minutes")
    if task:
        result["review_delay"] = delay
    return result
