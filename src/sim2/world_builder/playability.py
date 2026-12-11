"""Evaluate author-defined choice budgets over outcomes measured by a runtime."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ChoiceBudget:
    minimum: int
    options: int
    first_within: float
    gap_at_most: float
    categories: tuple[str, ...] = ()


@dataclass(frozen=True)
class ChoiceObservation:
    identity: str
    second: int
    category: str
    outcomes: dict[str, Any]


def evaluate_choices(
    observations: list[ChoiceObservation], budget: ChoiceBudget, *, start: int, end: int, speed: float,
) -> dict:
    """Count decisions whose replayed alternatives have distinct game consequences."""
    if end <= start or speed <= 0:
        raise ValueError("Invalid playtest interval or clock speed")
    width_counts: Counter[int] = Counter()
    categories: Counter[str] = Counter()
    known: set[str] = set()
    valid = []
    findings = []
    for row in sorted(observations, key=lambda item: item.second):
        if row.identity in known or not start <= row.second < end:
            findings.append(f"{row.identity}: repeated choice or outside the playtest window")
            continue
        known.add(row.identity)
        width = len({json.dumps(outcome, sort_keys=True, ensure_ascii=False) for outcome in row.outcomes.values()})
        width_counts[width] += 1
        if width < budget.options:
            findings.append(f"{row.identity}: {width} distinct outcomes, expected {budget.options}")
        if width >= 2:
            valid.append(row.second)
            categories[row.category] += 1
    gaps = [(right - left) / speed for left, right in zip([start, *valid], [*valid, end])]
    first, longest = gaps[0], max(gaps)
    if len(valid) < budget.minimum:
        findings.append(f"{len(valid)} choices with consequences, expected {budget.minimum}")
    if first > budget.first_within or longest > budget.gap_at_most:
        findings.append(f"first choice at {first:.2f}s, longest gap {longest:.2f}s")
    for category in budget.categories:
        if not categories[category]:
            findings.append(f"no distinct choice in category {category}")
    return {"passed": not findings, "findings": findings, "count": len(valid), "widths": dict(width_counts),
            "first": round(first, 2), "longest": round(longest, 2), "categories": dict(categories)}
