"""Store immutable execution definitions once per world save."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import zlib
from functools import lru_cache
from typing import Any

from .store import json_dumps


PLAN_REFERENCE = "plan_snapshot_digest"
PLAN_FIELDS = ("actions", "behavior_snapshot", "recipe_snapshots")
ACTION_DEFINITION_REFERENCE = "definition_snapshot_digest"


@lru_cache(maxsize=64)
def _compress(serialized: str) -> tuple[str, bytes]:
    payload = serialized.encode("utf-8")
    return hashlib.sha256(payload).hexdigest(), zlib.compress(payload)


@lru_cache(maxsize=64)
def _decompress(payload: bytes) -> dict[str, Any]:
    return json.loads(zlib.decompress(payload))


def pack_execution(connection: sqlite3.Connection, metadata: dict[str, Any]) -> str:
    plan = {key: metadata[key] for key in PLAN_FIELDS if key in metadata}
    if not plan:
        return json_dumps(metadata)
    digest, payload = _compress(json_dumps(plan))
    connection.execute(
        "INSERT OR IGNORE INTO bt_plan_snapshot(digest,compressed_json) VALUES (?,?)", (digest, payload),
    )
    execution = {key: value for key, value in metadata.items() if key not in PLAN_FIELDS}
    execution[PLAN_REFERENCE] = digest
    return json_dumps(execution)


def resolve_execution_plan(connection: sqlite3.Connection, metadata: dict[str, Any]) -> dict[str, Any]:
    """Read an immutable plan, including inline plans created by older builds."""
    digest = metadata.get(PLAN_REFERENCE)
    if not digest:
        return metadata
    row = connection.execute("SELECT compressed_json FROM bt_plan_snapshot WHERE digest=?", (digest,)).fetchone()
    if row is None:
        raise ValueError(f"Missing behavior plan snapshot {digest}")
    return _decompress(row[0])


def is_pinned_plan(plan: dict[str, Any]) -> bool:
    return all(key in plan for key in PLAN_FIELDS) and all(
        not step.get("action_id") or "definition_snapshot" in step for step in plan.get("actions") or ()
    )


def pack_action_execution(connection: sqlite3.Connection, metadata: dict[str, Any]) -> str:
    data = dict(metadata)
    definition = data.pop("definition_snapshot", None)
    if definition is not None:
        digest, payload = _compress(json_dumps(definition))
        connection.execute(
            "INSERT OR IGNORE INTO action_definition_snapshot(digest,compressed_json) VALUES (?,?)",
            (digest, payload),
        )
        data[ACTION_DEFINITION_REFERENCE] = digest
    return json_dumps(data)


def resolve_action_definition(connection: sqlite3.Connection, metadata: dict[str, Any]) -> dict[str, Any]:
    digest = metadata.get(ACTION_DEFINITION_REFERENCE)
    if not digest:
        return metadata.get("definition_snapshot") or {}
    row = connection.execute(
        "SELECT compressed_json FROM action_definition_snapshot WHERE digest=?", (digest,),
    ).fetchone()
    if row is None:
        raise ValueError(f"Missing action definition snapshot {digest}")
    return _decompress(row[0])


def finished_behavior_data(metadata: dict[str, Any], event_id: int) -> dict[str, Any]:
    return {"parameters": metadata.get("parameters") or {}, "result_event_id": event_id}
