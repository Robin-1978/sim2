"""Domain projections selected by an evolution task contract."""

from typing import Any


def agenda_obstacle(repo: Any, source: dict) -> dict | None:
    """Return the observed obstacle belonging to a persisted agenda event."""

    if not source.get("agenda_id") or not source.get("event_type", "").startswith("director.issue."):
        return None
    state = repo.metadata.get("director_agenda", {}) or {}
    issue = state.get("issues", {}).get(source["agenda_id"], {})
    if issue.get("status") != "waiting_god":
        return None
    return {
        "purpose": issue["question"],
        "condition": issue["obstacle"],
        "observations": issue["observations"],
        "progress": issue.get("progress", {}),
        "subjects": issue["subjects"],
    }


TASK_PROJECTIONS = {"agenda_obstacle": agenda_obstacle}
