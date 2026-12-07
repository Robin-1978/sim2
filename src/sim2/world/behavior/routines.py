"""Bind a shared resident routine to the world's ordered activity groups."""

from __future__ import annotations

from typing import Any


def routine_profile(config: dict[str, Any], actor_id: str) -> dict[str, Any]:
    profiles = config.get("profiles") or {}
    default = config.get("default", "default")
    return profiles.get((config.get("members") or {}).get(actor_id, default)) or {}


def routine_arguments(config: dict[str, Any], actor_id: str) -> dict:
    """Expand roster groups into ordered records for the configured BT ports."""
    profile = routine_profile(config, actor_id)
    groups = config.get("groups") or {}
    activities = []
    for part in profile.get("activities", []):
        if isinstance(part, str):
            activities.append({"behavior": part})
        elif "group" in part:
            activities.extend({"behavior": ref} for ref in groups[part["group"]])
        else:
            activities.append(part)
    return {"activities": activities, "minutes": profile.get("idle_minutes", 50)}
