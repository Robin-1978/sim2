"""Shared access rules for a resident's evidence and local sounds."""

from __future__ import annotations

from typing import Any


PARTICIPANT_FIELDS = ("target_id", "target_agent_id", "recipient_id", "listener_id", "speaker_id", "offerer_id")
PRIVATE_EVENT_PREFIXES = ("agent.", "memory.", "interaction.")
PRIVATE_EVENT_FIELDS = ("private", "recipient_id", "target_agent_id")


def _public_payload(event: dict[str, Any]) -> bool:
    return (event.get("visibility") in (None, "public")
            and not any(event.get(field) for field in PRIVATE_EVENT_FIELDS))


def public_event(event: dict[str, Any]) -> bool:
    return (_public_payload(event) and event.get("audience") in (None, [])
            and not str(event.get("event_type", "")).startswith(PRIVATE_EVENT_PREFIXES))


def personal_event(event: dict[str, Any], agent_id: str) -> bool:
    if event.get("actor_id") == agent_id:
        return True
    audience = event.get("audience")
    if audience:
        return isinstance(audience, list) and agent_id in audience
    observed_by = event.get("observed_by") or []
    return (
        any(event.get(key) == agent_id for key in PARTICIPANT_FIELDS)
        or (isinstance(observed_by, list) and agent_id in observed_by)
    )


def visible_evidence(event: dict[str, Any], reader: str, *, chapter_notice: bool = False) -> dict[str, Any] | None:
    if public_event(event) or (reader and personal_event(event, reader)):
        return event
    if chapter_notice and event.get("event_type") == "story.beat.activated" and _public_payload(event):
        notice = {key: event.get(key) for key in ("event_id", "event_type", "actor_id", "world_minute")}
        return {**notice, "summary": event.get("public_summary") or "A recorded chapter became active."}
    return None


def can_cite_event(event: dict[str, Any], agent_id: str) -> bool:
    return personal_event(event, agent_id) or (
        event.get("visibility") == "public" and public_event(event)
    )
