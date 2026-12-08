"""Project the facts needed for a single configured world Agent task."""

from __future__ import annotations

import math
from typing import Any

from ...dsl.evaluation import UNKNOWN, evaluate_tree
from ...dsl.expressions import parse_expression
from ...world.evolution.agent_roles import public_role_source


def _matches(value: Any, kind: str) -> bool:
    if kind == "string":
        return isinstance(value, str) and bool(value.strip()) and len(value) <= 200
    if kind == "boolean":
        return type(value) is bool
    if kind == "integer":
        return type(value) is int and abs(value) <= 2**53 - 1
    return type(value) in (int, float) and abs(value) <= 2**53 - 1 and math.isfinite(value)


def project_source(event: dict[str, Any], fields: dict[str, str]) -> dict[str, Any] | None:
    if not public_role_source(event) or any(not _matches(event.get(key), kind) for key, kind in fields.items()):
        return None
    return {
        "event_id": event["event_id"], "event_type": event["event_type"], "world_minute": event["world_minute"],
        "fields": {key: event[key] for key in fields},
    }


def compile_role_evidence(repo: Any, task: dict[str, Any], source_event_id: int) -> tuple[dict[str, Any], str]:
    rows = repo.events.events_by_ids([source_event_id])
    if not rows or rows[0]["event_type"] not in task["events"]:
        return {}, "source_unavailable"
    event = rows[0]
    fields = task["inputs"]
    source = project_source(event, fields["source"])
    if source is None:
        return {}, "source_not_public_or_incomplete"
    world = repo.metadata.world_properties() if fields["world"] else {}
    missing = [key for key, kind in fields["world"].items() if not _matches(world.get(key), kind)]
    if missing:
        return {"missing_world_fields": missing}, "world_fields_unavailable"
    facts = {key: world[key] for key in fields["world"]}
    values = {f"source.{key}": value for key, value in source["fields"].items()}
    values.update({f"world.{key}": value for key, value in facts.items()})
    choices = {}
    for choice, contract in task["outputs"].items():
        guard = contract.get("when")
        if not guard or evaluate_tree(parse_expression(guard), lambda path: values.get(path, UNKNOWN),
                                      lambda path, key: values.get(f"{path}.{key}", UNKNOWN)) is True:
            choices[choice] = contract["description"]
    minute = repo.metadata.world_minute()
    return {"source": source, "world": facts, "choices": choices, "world_minute": minute}, "" if choices else "no_eligible_output"
