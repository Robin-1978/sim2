"""Verify outcome provenance across current and archived agenda protocols."""

from typing import Any

from ..visibility import public_event


def public_evidence(event: dict) -> bool:
    return public_event(event) and not event["event_type"].startswith("director.issue.")


def verified_agenda_resolution(repo: Any, event: dict, issue: dict | None = None) -> bool:
    if event.get("event_type") != "director.issue.resolved":
        return False
    if event.get("resolution_kind") in {"payment", "execution", "other"}:
        return True

    # The first typed review protocol recorded its verdict in issue state only.
    # Automatic legacy resolutions have no matching explicit review verdict.
    if issue is None:
        issues = (repo.metadata.get("director_agenda", {}) or {}).get("issues", {})
        issue = issues.get(event.get("agenda_id"), {})
    ids = event.get("source_event_ids") or []
    if not ids or issue.get("event_id") != event["event_id"] or issue.get("receipt_ids") != ids:
        return False
    if not any(row.get("decision") == "resolve" and row.get("receipt_ids") == ids
               for row in issue.get("candidate_history", [])):
        return False
    receipts = repo.events.events_by_ids(ids)
    return (len(receipts) == len(set(ids)) and all(map(public_evidence, receipts))
            and any(type(row.get("paid")) in (int, float) and row["paid"] > 0 for row in receipts))
