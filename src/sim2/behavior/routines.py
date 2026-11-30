"""Bind a shared resident routine to the world's ordered activity groups."""

from __future__ import annotations

from typing import Any


def routine_nodes(config: dict[str, Any], actor_id: str) -> list[dict[str, Any]]:
    groups = config.get("groups") or {}
    profiles = config.get("profiles") or {}
    default = config.get("default", "default")
    profile = profiles.get((config.get("members") or {}).get(actor_id, default)) or {}
    children = []
    for part in profile.get("activities", []):
        if isinstance(part, dict) and "action" in part:
            children.append({"type": "action", "action_id": part["action"], "parameters": {}})
            continue
        if isinstance(part, dict) and "behavior" in part:
            children.append({"type": "sequence", "children": [
                {"type": "condition", "expression": part["when"]},
                {"type": "behavior", "behavior_id": part["behavior"]},
            ]})
            continue
        refs = groups[part["group"]] if isinstance(part, dict) else [part]
        children.extend({"type": "behavior", "behavior_id": ref} for ref in refs)
    children.append({"type": "wait", "minutes": profile.get("idle_minutes", 50)})
    return [{"type": "selector", "children": children}]
