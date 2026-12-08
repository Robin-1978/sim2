"""Shared tool-call and entity projections for the growth verification scripts."""

from __future__ import annotations

import json
from typing import Any

from sim2.platform.runtime import Platform


def call_names(turn: Any) -> list[str]:
    names = []
    for item in (turn.response or {}).get("tool_calls") or []:
        function = item.get("function") if isinstance(item, dict) else {}
        if isinstance(function, dict):
            names.append(str(function.get("name")))
    return names


def behavior_choice(turn: Any) -> str:
    for item in (turn.response or {}).get("tool_calls") or []:
        function = item.get("function") if isinstance(item, dict) else {}
        if not isinstance(function, dict) or function.get("name") != "request_behavior":
            continue
        args = function.get("arguments") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {}
        return str((args or {}).get("choice") or "")
    return ""


def resources(platform: Platform) -> list[dict[str, Any]]:
    entities = platform.store.repositories.entities
    return [
        entities.get_entity(item["id"])
        for kind in ("resource", "material")
        for item in entities.entities_of_type(kind)
    ]
