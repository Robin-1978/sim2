"""Ordered, source-bound receipt requirements for development plans."""

from __future__ import annotations

from typing import Any


def bind_observation_match(stage: dict, source: dict) -> dict | None:
    match = dict(stage.get("match", {}))
    for field, source_field in stage.get("match_source", {}).items():
        value = source.get(source_field)
        if type(value) not in (str, int, float):
            return None
        match[field] = value
    return match


def matching_receipts(events: Any, stage: dict, source: dict, *, after: int, limit: int,
                      through_minute: int | None, public_only: bool) -> list[dict]:
    match = bind_observation_match(stage, source)
    if match is None:
        return []
    return events.recent_events_by_types(
        [stage["event"]], after_event_id=after, actor_id=match.pop("actor_id", None),
        payload_fields=match, limit=limit, oldest_first=True, through_minute=through_minute, public_only=public_only,
    )


def validate_observation_stage(stage: Any) -> None:
    if (not isinstance(stage, dict) or set(stage) - {"event", "count", "match", "match_source"}
            or not isinstance(stage.get("event"), str) or not stage["event"].strip()
            or type(stage.get("count", 1)) is not int or not 1 <= stage.get("count", 1) <= 12):
        raise ValueError("director gap observe requires an event and 1–12 receipts")
    for field in ("match", "match_source"):
        match = stage.get(field, {})
        if not isinstance(match, dict) or any(
            not isinstance(key, str) or not key.isidentifier() or type(value) not in (str, int, float)
            for key, value in match.items()
        ):
            raise ValueError(f"invalid director observation {field}")
    bindings = stage.get("match_source", {})
    if (any(not isinstance(value, str) or not value.isidentifier() for value in bindings.values())
            or set(bindings).intersection(stage.get("match", {}))
            or ("actor_id" in stage.get("match", {}) and not isinstance(stage["match"]["actor_id"], str))):
        raise ValueError("invalid director observation field binding")


def observation_receipts(
    events: Any, observe: dict, source: dict, *, through_minute: int | None = None, public_only: bool = False,
) -> tuple[list[int], bool]:
    """Read the earliest ordered receipts for this particular source."""
    cursor = source["event_id"]
    ids = []
    for stage in [observe, *observe.get("then", [])]:
        count = stage.get("count", 1)
        receipts = matching_receipts(events, stage, source, after=cursor, limit=count,
                                     through_minute=through_minute, public_only=public_only)
        ids.extend(row["event_id"] for row in receipts)
        if len(receipts) < count:
            return ids, False
        cursor = ids[-1]
    return ids, True
