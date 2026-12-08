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
    event_id = block.get("failed_event_id")
    revision = block.get("failed_world_revision")
    return store.repositories.events.has_event_since(
        failure_recovery_events(store), failed_at,
        event_id=int(event_id) if event_id is not None else None,
        revision=int(revision) if event_id is None and revision is not None else None,
    )
