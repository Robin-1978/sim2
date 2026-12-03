"""Project validated receipts into bounded, attributable personal memories."""

from __future__ import annotations

from typing import Any

from ..perception.event_access import personal_event


OUTCOME_STATES = {
    "behavior.completed": "confirmed",
    "behavior.failed": "failed",
    "behavior.interrupted": "failed",
    "trade.completed": "confirmed",
    "research.completed": "confirmed",
    "exploration.completed": "observed",
    "object.recovered": "confirmed",
}


def receipt_summary(event: dict[str, Any]) -> str:
    if event.get("event_type") == "trade.completed" and event.get("give") and event.get("want"):
        return (f"{event.get('offerer_id')} traded {event['give']} "
                f"to {event.get('recipient_id')} for {event['want']}.")[:500]
    outcome = event.get("outcome") or {}
    summary = event.get("summary") or event.get("result") or outcome.get("result")
    return str(summary).strip()[:500] if isinstance(summary, (str, int, float)) else ""


def receipt_fields(event: dict[str, Any], fields: list[str]) -> dict[str, Any]:
    return {key: event[key] for key in fields if type(event.get(key)) in (str, int, float) and event[key] != ""}


def receipt_recipients(event: dict[str, Any], policy: dict[str, Any]) -> list[str]:
    candidates = [event.get("actor_id"), *(event.get(key) for key in policy.get("participants", []))]
    return list(dict.fromkeys(
        person for person in candidates if isinstance(person, str) and person
        and (not event.get("audience") or personal_event(event, person))
    ))
