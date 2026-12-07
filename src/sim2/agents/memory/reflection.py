"""Evidence an Agent needs before a reflection may record a durable lesson."""

from __future__ import annotations

from typing import Any

# Event types that count as something observable to reflect on, besides a
# completed outcome or a stored memory.  Both reflection gates read this one
# set: the view check in ``AgentIntentGateway.reflection_has_evidence`` and the
# ``record_experience`` tool in ``AgentToolExecutor``.
MEANINGFUL_REFLECTION_EVENTS = frozenset({
    "behavior.completed",
    "behavior.failed",
    "behavior.interrupted",
    "dialogue.completed",
    "trade.completed",
    "trade.offer_created",
    "trade.countered",
    "exploration.completed",
    "research.completed",
    "object.recovered",
    "relationship.changed",
    "world.change.world_property",
})


def _routine_result(event: dict) -> tuple | None:
    if event.get("event_type") != "behavior.completed" or not event.get("behavior_id"):
        return None
    outcome = event.get("outcome") or {}
    return (event.get("actor_id"), event["behavior_id"], event.get("result"), outcome.get("delta"), event.get("domain_result"),
            event.get("target_id"), event.get("location_id"))


def recent_reflection_events(store: Any, actor_id: str, *, after: int | None = None, limit: int = 8) -> list[dict]:
    repo = store.repositories
    rules = repo.metadata.config_fields("rules", "memory_receipts")
    receipts = rules.get("memory_receipts") or {}
    return repo.events.recent_events_by_types(
        sorted(MEANINGFUL_REFLECTION_EVENTS | receipts.keys()),
        participant_id=actor_id, after_event_id=after, limit=limit,
    )


def daily_reflection_evidence(store: Any, actor_id: str) -> tuple[str, int, bool]:
    """Skip identical routine completions; failures or a change in result deserve another look."""
    key = f"reflection_evidence:{actor_id}"
    repo = store.repositories
    previous = repo.metadata.get(key, None)
    events = recent_reflection_events(store, actor_id, after=previous, limit=65)
    if not events:
        initial_memory = previous is None and bool(repo.memory.list_memories(actor_id, limit=1))
        return key, previous or 0, initial_memory
    cursor = events[0]["event_id"]
    prior = repo.events.events_by_ids([previous]) if previous else []
    routine = _routine_result(prior[0]) if prior else None
    if routine is not None and len(events) < 65 and all(_routine_result(event) == routine for event in events):
        with store.transaction():
            repo.metadata.set(key, max(cursor, repo.metadata.get(key, 0)))
        return key, cursor, False
    return key, cursor, True
