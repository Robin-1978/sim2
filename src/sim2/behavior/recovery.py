from __future__ import annotations

from typing import Any


DEFAULT_RECOVERY_EVENTS = {
    "resource.regenerated",
    "resource.changed",
    "entity.created",
    "definition.registered",
    "behavior.registered",
    "institution.activated",
    "institution.allocation_completed",
    "story.beat.activated",
    "research.completed",
    "exploration.completed",
}


def failure_recovery_events(store: Any) -> set[str]:
    rules = store.repositories.metadata.get("rules", {}) or {}
    configured = rules.get("failure_recovery_events")
    if isinstance(configured, str):
        configured = [configured]
    values = {str(item).strip() for item in (configured or []) if str(item).strip()}
    return values or set(DEFAULT_RECOVERY_EVENTS)


def failure_block_recovered(store: Any, block: dict[str, Any] | None) -> bool:
    """Return whether a failed activity has a persisted recovery signal."""

    if not isinstance(block, dict):
        return True
    timestamp = block.get("failed_at")
    failed_at = int(timestamp) if timestamp is not None else -1
    if failed_at < 0:
        return True
    events = failure_recovery_events(store)
    if not events:
        return False
    placeholders = ",".join("?" for _ in events)
    if (event_id := block.get("failed_event_id")) is not None:
        after = "event_id>?"
        bounds = (int(event_id),)
    elif (revision := block.get("failed_world_revision")) is not None:
        after = "(world_minute>? OR (world_minute=? AND json_extract(data_json, '$.world_revision')>?))"
        bounds = (failed_at, failed_at, int(revision))
    else:
        after = "world_minute>?"
        bounds = (failed_at,)
    row = store.connection.execute(
        f"SELECT 1 FROM event_log WHERE {after} AND event_type IN ({placeholders}) LIMIT 1",
        (*bounds, *sorted(events)),
    ).fetchone()
    return row is not None
