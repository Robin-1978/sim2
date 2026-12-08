from __future__ import annotations

from typing import Any

from ..infra.storage.store import WorldStore


def record_rejected_intent(
    store: WorldStore,
    intent_id: str,
    actor_id: str,
    intent_type: str,
    data: dict[str, Any],
    result: dict[str, Any],
) -> dict[str, Any]:
    """Record the submitted intent and its rejection in the same transaction."""

    with store.transaction():
        minute = store.repositories.metadata.world_minute()
        store.repositories.evolution.create_intent(intent_id, actor_id, intent_type, data, minute)
        store.repositories.evolution.finish_intent(intent_id, "rejected", result)
    return result
