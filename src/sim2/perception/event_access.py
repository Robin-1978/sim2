"""Shared access rules for a resident's evidence and local sounds."""

from __future__ import annotations

from typing import Any


PARTICIPANT_FIELDS = ("target_id", "recipient_id", "listener_id", "speaker_id", "offerer_id")
UNRESTRICTED_AUDIENCE = (
    "(COALESCE(json_type(data_json,'$.audience'),'null')='null' OR json_extract(data_json,'$.audience')='[]')"
)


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


def personal_event_filter(agent_id: str) -> tuple[str, list[str]]:
    references = [f"json_extract(data_json,'$.{field}')=?" for field in PARTICIPANT_FIELDS]
    observed = "(json_type(data_json,'$.observed_by')='array' AND EXISTS (SELECT 1 FROM json_each(data_json,'$.observed_by') WHERE value=?))"
    audience = "(json_type(data_json,'$.audience')='array' AND EXISTS (SELECT 1 FROM json_each(data_json,'$.audience') WHERE value=?))"
    clause = f"(actor_id=? OR {audience} OR ({UNRESTRICTED_AUDIENCE} AND ({' OR '.join([*references, observed])})))"
    return clause, [agent_id] * (3 + len(references))
