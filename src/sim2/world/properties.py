"""Resolve authored world property references for reads and effects."""

from __future__ import annotations

from typing import Any


def world_property_key(store: Any, ref: str) -> str:
    return property_key((store.repositories.metadata.get("rules", {}) or {}).get("world_property_labels", {}), ref)


def property_key(labels: dict, ref: str) -> str:
    if ref in labels:
        return ref
    identifier = "_".join(ref.casefold().split())
    if identifier in labels:
        return identifier
    matches = [key for key, spec in labels.items() if isinstance(spec, dict) and spec.get("label") == ref]
    return matches[0] if len(matches) == 1 else ref


def clamp_world_property(spec: Any, value: Any) -> Any:
    if isinstance(spec, dict) and spec.get("unit") == "percent" and type(value) in (float, int):
        if isinstance(spec.get("max"), (float, int)):
            value = min(value, spec["max"])
        if isinstance(spec.get("min"), (float, int)):
            value = max(value, spec["min"])
    return value
