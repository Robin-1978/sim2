"""Incremental public receipts and summaries for a Director observation."""

from __future__ import annotations

from math import isfinite
from typing import Any

from .observation import matching_receipts, observation_receipts


def observation_progress(events: Any, observation: dict, origin: int, minute: int, previous: dict) -> dict:
    """Retain bounded receipt details with cumulative counts and quantities."""
    if observation.get("then"):
        ids, complete = observation_receipts(events, observation, {"event_id": origin},
                                             through_minute=minute, public_only=True)
        rows = events.events_by_ids(ids)
        if not rows or len(rows) == previous.get("count"):
            return previous
        progress = {}
    else:
        after = max(origin, previous.get("last_id", 0))
        rows = []
        progress = dict(previous)
        while batch := matching_receipts(
            events, observation, {"event_id": origin}, after=after, limit=200,
            through_minute=minute, public_only=True,
        ):
            update = _add_receipts(progress, batch, observation["label"])
            after = update["last_id"]
            progress = update
            rows = batch
        if not rows:
            return previous
        progress["complete"] = progress["count"] >= observation.get("count", 1)
        return progress
    progress = _add_receipts(progress, rows, observation["label"], aggregate=False)
    progress["complete"] = complete
    return progress


def _add_receipts(progress: dict, rows: list[dict], label: str, *, aggregate: bool = True) -> dict:
    totals = dict(progress.get("totals", {}))
    if aggregate:
        for row in rows:
            for key in ("units", "paid"):
                amount = row.get(key)
                if type(amount) in (float, int) and isfinite(amount) and amount > 0:
                    totals[key] = totals.get(key, 0) + amount
    last = rows[-1]
    return {"label": label, "count": progress.get("count", 0) + len(rows), "totals": totals,
            "receipt_ids": [*progress.get("receipt_ids", []), *(row["event_id"] for row in rows)][-12:],
            "last_id": last["event_id"], "minute": last["world_minute"],
            "fact": str(last.get("summary") or last.get("fact") or last.get("result") or last["event_type"])[:260]}
