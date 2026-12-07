"""Ordered, source-bound receipt requirements for development plans."""

from __future__ import annotations

from math import isfinite
from typing import Any


def receipt_value(data: dict[str, Any], path: str) -> Any:
    value: Any = data
    for part in path.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    if path == "location_id" and value is None:
        return receipt_value(data, "outcome.actual.location")
    return value


def observable_scalar(value: Any) -> bool:
    return (type(value) in (str, int, float, bool) and (type(value) is not float or isfinite(value))
            and (not isinstance(value, str) or 0 < len(value) <= 180))


def receipt_matches(data: dict[str, Any], match: dict[str, Any]) -> bool:
    for key, expected in match.items():
        actual = receipt_value(data, key)
        if type(actual) is not type(expected) and not (type(actual) in (int, float) and type(expected) in (int, float)):
            return False
        if actual != expected:
            return False
    return True


def matches_receipt_window(row: dict, *, after: int, through_minute: int) -> bool:
    return row["event_id"] > after and row["world_minute"] <= through_minute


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


def observed_completion(progress: dict, stage: dict) -> list[int] | None:
    """Reuse a complete observation's ordered receipts while all of them are retained."""
    ids = progress.get("receipt_ids", [])
    if not progress.get("complete") or len(ids) != progress["count"]:
        return None
    return ids if stage.get("then") else ids[:stage.get("count", 1)]
