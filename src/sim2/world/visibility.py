"""Shared access rules for a resident's evidence and local sounds."""

from __future__ import annotations

from typing import Any


PARTICIPANT_FIELDS = ("target_id", "recipient_id", "listener_id", "speaker_id", "offerer_id")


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


def can_cite_event(event: dict[str, Any], agent_id: str) -> bool:
    return personal_event(event, agent_id) or (
        event.get("visibility") == "public" and not event.get("audience")
    )
