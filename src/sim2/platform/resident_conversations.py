"""Package-authored conversation topics for behavior-tree residents."""

from __future__ import annotations

from typing import Any

from ..world.context import calendar_context


def resident_conversation(rules: dict[str, Any], resident_id: str) -> dict[str, Any]:
    conversations = rules.get("resident_conversations") or {}
    if not isinstance(conversations, dict) or not conversations:
        return {}
    default = conversations.get("default") or {}
    profile = (conversations.get("residents") or {}).get(resident_id) or {}
    return {**default, **profile, "topics": {**(default.get("topics") or {}), **(profile.get("topics") or {})}}


def authored_reply(store: Any, conditions: Any, resident: dict[str, Any], topic: str, *, speaker_id: str | None = None) -> str:
    rules = store.repositories.metadata.get("rules", {}) or {}
    profile = resident_conversation(rules, str(resident["id"]))
    entry = profile.get("topics", {}).get(topic)
    if not isinstance(entry, dict):
        return ""
    world = store.repositories.metadata.get("world_properties", {}) or {}
    for line in entry.get("lines") or []:
        condition = line.get("when")
        if condition and not conditions.evaluate(str(condition), agent=resident, world=world, context=calendar_context(store)):
            continue
        if receipt := line.get("speaker_receipt"):
            if not isinstance(receipt, dict) or not receipt.get("type") or not speaker_id:
                continue
            if not store.repositories.events.recent_events_by_types(
                [receipt["type"]], actor_id=speaker_id, action_ids=receipt.get("actions") or (), limit=1,
            ):
                continue
        return str(line.get("text") or "")
    return ""
