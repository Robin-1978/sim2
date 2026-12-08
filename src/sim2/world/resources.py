"""Configured resource and object quantities."""

from __future__ import annotations

from typing import Any


def entity_quantity(entity: dict[str, Any]) -> float:
    """Read a configured stock quantity without knowing its world name."""

    state = entity.get("initial_state") if isinstance(entity.get("initial_state"), dict) else {}
    value = entity.get("amount")
    if value is None:
        value = state.get("quantity", state.get("amount", 0))
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0
