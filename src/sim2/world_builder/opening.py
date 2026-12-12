"""Verify the draft's first decision through the normal Platform runtime."""

from __future__ import annotations

from contextlib import closing
from itertools import islice, product
from pathlib import Path
from shutil import copyfile
from typing import Any

from ..platform.runtime import Platform
from ..world.intents.models import BehaviorIntent
from .playability import ChoiceBudget, ChoiceObservation, evaluate_choices


OPENING_MINUTES = 15
OPENING_ALTERNATIVES = 3
MAX_BRANCHES_PER_ACTOR = 12


def _opening_intents(actor_id: str, view: dict):
    for behavior in view["executable_behaviors"]:
        ref = behavior["ref"]
        parameters = behavior.get("parameter_candidates") or {}
        values = []
        for name, spec in parameters.items():
            options = [option.get("value", option.get("name")) for option in spec.get("options") or ()
                       if option.get("available", True)]
            if not options and (not spec["required"] or spec.get("default") is not None):
                options = [None]
            values.append(options)
        for combination in islice(product(*values), OPENING_ALTERNATIVES):
            args = {name: value for name, value in zip(parameters, combination) if value is not None}
            label = behavior["choice"]
            if args:
                label += " (" + ", ".join(f"{key}={value}" for key, value in args.items()) + ")"
            yield label, BehaviorIntent(
                actor_id, ref, {}, args, "Verify an offered opening choice.", 1.0, "world-builder-opening",
                observed_world_revision=view["world_revision"], observed_agent_revision=view["agent_revision"],
            )


def _visible_consequences(platform: Platform, actor_id: str) -> dict[str, Any]:
    view = platform.decision_view(actor_id)
    actor = view["self"]
    public = platform.observer_view(event_limit=0)
    consequences = {
        f"world.{key}": value for key, value in public["world_properties"].items()
    }
    consequences.update({f"self.{row['id']}": row["value"] for row in actor["attributes"]})
    consequences.update({f"inventory.{name}": value for name, value in view["inventory"].items()})
    consequences.update({f"nearby.{item['id']}": item["known_state"] for item in view["nearby_entities"]
                         if item.get("id") and item.get("known_state")})
    consequences["self.location"] = actor["location"]
    return consequences


def _branch(checkpoint: Path, destination: Path, actor_id: str, intent: BehaviorIntent | None) -> tuple[dict, str]:
    copyfile(checkpoint, destination)
    with closing(Platform(destination)) as platform:
        start = platform.submit_behavior(intent) if intent else None
        if start is not None and start.get("status") != "accepted":
            return {}, str(start.get("message") or start.get("failed_check") or "rejected")
        for _ in range(OPENING_MINUTES):
            platform.step()
        if start is not None:
            outcome, _ = platform.behavior_outcome_evidence(actor_id, start["execution_id"])
            if not outcome or outcome["event_type"] != "behavior.completed":
                return {}, str(outcome.get("result") if outcome else "did not finish within the opening window")
        return _visible_consequences(platform, actor_id), "completed"


def verify_opening_choices(platform: Platform, root: Path) -> dict:
    """Execute offered alternatives and compare their visible state at an equal time."""

    checkpoint = platform.snapshot(root / "opening.sqlite")
    candidates = []
    reports = []
    budget = ChoiceBudget(1, OPENING_ALTERNATIVES, 0, OPENING_MINUTES * 60)
    for actor in platform.observer_view(event_limit=0)["agents"]:
        actor_id = actor["id"]
        view = platform.decision_view(actor_id)
        offers = list(islice(_opening_intents(actor_id, view), MAX_BRANCHES_PER_ACTOR))
        if len(offers) < OPENING_ALTERNATIVES:
            candidates.append(f"{actor['name']}: {len(offers)} offered alternatives")
            continue
        base, _ = _branch(checkpoint, root / "opening-control.sqlite", actor_id, None)
        outcomes = {}
        attempts = {}
        for index, (label, intent) in enumerate(offers):
            state, status = _branch(checkpoint, root / f"opening-option-{index}.sqlite", actor_id, intent)
            delta = {key: state.get(key) for key in base.keys() | state.keys() if base.get(key) != state.get(key)}
            if status == "completed" and delta:
                outcomes[label] = delta
            attempts[label] = status if status != "completed" or delta else "same visible state as doing nothing"
        observation = ChoiceObservation(actor["name"], 0, "opening", outcomes)
        report = evaluate_choices([observation], budget, start=0, end=OPENING_MINUTES * 60, speed=1)
        report.update(actor=actor_id, minutes=OPENING_MINUTES, attempts=attempts, outcomes=outcomes)
        if report["passed"]:
            return report
        reports.append(report)
    if reports:
        return max(reports, key=lambda item: max(item["widths"], default=0))
    detail = ", ".join(candidates[:6])
    return {
        "passed": False, "count": 0, "widths": {}, "minutes": OPENING_MINUTES,
        "findings": [f"Offer {OPENING_ALTERNATIVES} executable opening alternatives to one character. "
                     f"Initial view: {detail or 'no character with visible options'}."],
    }
