"""Project the save's clock according to its authored calendar."""

from __future__ import annotations

from typing import Any

from ..infra.storage.store import WorldStore
from ..world.time import calendar_at, minutes_until_phase


def world_time_view(store: WorldStore, minute: int | None = None) -> dict[str, Any]:
    metadata = store.repositories.metadata
    setting = metadata.config_fields("setting", "calendar", "world_clock", "season")
    return calendar_at(setting, metadata.world_minute() if minute is None else minute)


def minutes_until_next_day_phase(store: WorldStore, minute: int | None = None, *, phase: str | None = None) -> int | None:
    metadata = store.repositories.metadata
    setting = metadata.config_fields("setting", "calendar", "world_clock")
    return minutes_until_phase(setting, metadata.world_minute() if minute is None else minute, phase=phase)


def day_phase_duration(store: WorldStore, phase: str, elapsed_minutes: int = 0) -> int | None:
    minute = store.repositories.metadata.world_minute() + elapsed_minutes
    return minutes_until_next_day_phase(store, minute, phase=phase)
