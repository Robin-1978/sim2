"""Measure a human observer's decision log against a Three Banners replay."""

from collections import Counter
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from sim2.platform.rts.persistence import Replay

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    elapsed: int = Field(ge=0)
    world_second: int = Field(ge=0)
    trigger_receipt: int = Field(gt=0)
    subject: Label
    options: list[Label] = Field(min_length=2)
    recognized: list[Label] | None
    chosen: Label | None
    assisted: bool
    note: Label


class ObservationLog(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    map_id: Label
    season: int = Field(gt=0)
    faction: Label
    duration_seconds: int = Field(gt=0)
    decisions: list[Observation]


def measure_observations(log: ObservationLog, replay: Replay, faction: str, season: int) -> dict:
    if (log.map_id, log.season, log.faction) != (replay.scenario.map_id, season, faction):
        raise ValueError("Observation log and selected replay map, season or faction differ")
    events = {event.id: event for event in replay.saved.events}
    handoffs = [event for event in events.values() if event.kind == "faction.controller"
                and event.data["faction"] == faction]
    seen = set()
    previous_wall, previous_world = 0, replay.base.second
    for row in log.decisions:
        event = events.get(row.trigger_receipt)
        if (not event or event.season != season or event.second > row.world_second
                or event.audience and faction not in event.audience):
            raise ValueError("Each decision needs a visible trigger receipt available at that moment")
        if not (previous_wall <= row.elapsed <= log.duration_seconds
                and previous_world <= row.world_second <= replay.saved.second):
            raise ValueError("Observation times must be ordered and within the recorded session")
        if not (season - 1) * replay.scenario.season_seconds <= row.world_second <= season * replay.scenario.season_seconds:
            raise ValueError("Observation falls outside the selected season")
        control = replay.base.control[faction].kind
        for transfer in handoffs:
            if transfer.second > row.world_second:
                break
            control = transfer.data["controller"]
        if control != "player":
            raise ValueError("Decision recorded outside the player's control")
        key = (row.trigger_receipt, row.subject)
        if key in seen:
            raise ValueError("Repeated decision on the same subject and trigger")
        seen.add(key)
        options, recognized = set(row.options), row.recognized or []
        if (len(options) != len(row.options) or len(set(recognized)) != len(recognized)
                or not set(recognized) <= options or row.chosen is not None and row.chosen not in options):
            raise ValueError("Options and recognized choices must be distinct and drawn from this decision")
        previous_wall, previous_world = row.elapsed, row.world_second

    window = min(log.duration_seconds, 600)
    rows = [row for row in log.decisions if row.elapsed <= window]
    times = [0, *(row.elapsed for row in rows), window]
    widths = Counter(min(len(row.options), 4) for row in rows)
    return {
        "source": "observer_annotations", "session_seconds": log.duration_seconds,
        "window_seconds": window, "full_ten_minutes": window == 600, "opportunities": len(rows),
        "recognized_two_or_more": sum(len(row.recognized or []) >= 2 for row in rows),
        "recognition_unknown": sum(row.recognized is None for row in rows),
        "independent_decisions": sum(row.chosen is not None and not row.assisted for row in rows),
        "assisted_decisions": sum(row.chosen is not None and row.assisted for row in rows),
        "width": {"two": widths[2], "three": widths[3], "four_or_more": widths[4]},
        "first_opportunity_seconds": rows[0].elapsed if rows else None,
        "longest_gap_seconds": max(b - a for a, b in zip(times, times[1:])),
        "remaining_to_20_observed": max(0, 20 - len(rows)) if window == 600 else None,
        "decisions": [row.model_dump() for row in log.decisions],
    }
