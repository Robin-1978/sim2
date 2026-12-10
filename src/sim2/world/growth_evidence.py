"""Match a later character event to a registered unit using the world's evidence specification."""

from __future__ import annotations

from collections.abc import Iterable
import re
from dataclasses import dataclass, field
from functools import lru_cache
from importlib.resources import files
from typing import Any

import yaml

from ..dsl.evaluation import UNKNOWN, evaluate_tree
from ..dsl.expressions import parse_expression, reference_paths


@lru_cache(maxsize=1)
def _profiles() -> dict:
    return yaml.safe_load(files(__package__).joinpath("growth_evidence.yaml").read_text(encoding="utf-8"))


def evidence_rules(spec: Any) -> list:
    if isinstance(spec, str):
        if spec not in _profiles():
            raise ValueError(f"unknown growth evidence profile: {spec}")
        return _profiles()[spec]
    return spec


def validate_evidence(spec: Any) -> None:
    rules = evidence_rules(spec)
    if not isinstance(rules, list) or not rules:
        raise ValueError("growth evidence requires at least one registered/used rule")
    for rule in rules:
        if not isinstance(rule, dict) or not {"registered", "used"} <= set(rule) <= {"registered", "used", "minimum_uses", "distinct_by"}:
            raise ValueError("growth evidence rule requires registered and used selectors")
        if type(rule.get("minimum_uses", 1)) is not int or not 1 <= rule.get("minimum_uses", 1) <= 8:
            raise ValueError("growth evidence minimum_uses must be between 1 and 8")
        distinct = rule.get("distinct_by")
        if distinct is not None and (not isinstance(distinct, str) or not re.fullmatch(r"\w+(?:\.\w+)*", distinct)):
            raise ValueError("growth evidence distinct_by must name an event field")
        widths = set()
        for phase in ("registered", "used"):
            selectors = rule[phase]
            if not isinstance(selectors, list) or not selectors:
                raise ValueError("growth evidence selectors must be a non-empty list")
            for selector in selectors:
                if not isinstance(selector, dict) or set(selector) - {"event", "key", "when", "label"}:
                    raise ValueError("unknown growth evidence selector field")
                if not isinstance(selector.get("event"), str) or not selector["event"].strip():
                    raise ValueError("growth evidence selector requires an event name")
                key = selector.get("key")
                if not isinstance(key, list) or not key:
                    raise ValueError("growth evidence key must list the identifying event fields")
                paths = key + ([selector["label"]] if "label" in selector else [])
                if any(not isinstance(p, str) or not re.fullmatch(r"\w+(?:\.\w+)*", p) for p in paths):
                    raise ValueError("invalid field path in growth evidence selector")
                widths.add(len(key))
                if "when" in selector:
                    if not isinstance(selector["when"], str):
                        raise ValueError("growth evidence when must be a DSL expression")
                    tree = parse_expression(selector["when"])
                    if any(not path.startswith("event.") for path in reference_paths(tree)):
                        raise ValueError("growth evidence conditions read event fields only")
        if len(widths) != 1:
            raise ValueError("registered and used evidence keys must have equal length")


def _field(data: dict, path: str) -> Any:
    value = data
    for part in path.split("."):
        if not isinstance(value, dict) or part not in value:
            return UNKNOWN
        value = value[part]
    return value


def _key(selector: dict, event: dict) -> tuple | None:
    key = tuple(_field(event, path) for path in selector["key"])
    if any(value is None or not isinstance(value, (str, float, int)) for value in key):
        return None
    if selector.get("when"):
        def resolve(path: str) -> Any:
            return _field(event, path.removeprefix("event."))
        try:
            result = evaluate_tree(parse_expression(selector["when"]), resolve, lambda path, index: resolve(f"{path}.{index}"))
        except (TypeError, ValueError):
            return None
        if result is UNKNOWN or not result:
            return None
    return key


@dataclass
class GrowthEvidence:
    registration: int | None = None
    registered_minute: int = 0
    subject: str = ""
    commission_task_id: str = ""
    outcome: int | None = None
    first_use: int | None = None
    first_use_minute: int = 0
    use_event_ids: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class GrowthEvent:
    event_id: int
    event_type: str
    world_minute: int
    actor_id: str | None
    character_action: bool
    facts: dict[str, Any]


def growth_evidence_event_types(spec: Any) -> tuple[str, ...]:
    return tuple(dict.fromkeys(selector["event"] for rule in evidence_rules(spec)
                               for phase in ("used", "registered") for selector in rule[phase]))


def match_growth_evidence(events: Iterable[GrowthEvent], spec: Any, *, plan_id: str = "") -> GrowthEvidence:
    """Match an ordered stream of receipts from a plan's observation window."""

    # Use is matched before registration so an event cannot prove its own adoption.
    selectors: dict[str, list] = {}
    rules = evidence_rules(spec)
    for index, rule in enumerate(rules):
        for phase in ("used", "registered"):
            for item in rule[phase]:
                selectors.setdefault(item["event"], []).append((phase, index, item))
    registered: dict[tuple, GrowthEvidence] = {}
    witnesses: dict[tuple, set] = {}
    first_used = None
    for event in events:
        data = {**event.facts, "actor_id": event.actor_id}
        new = {}
        for phase, index, selector in selectors.get(event.event_type, ()):
            key = _key(selector, data)
            if key is None:
                continue
            unit = (index, key)
            if phase == "registered":
                commissioned = data.get("commission_plan_id")
                if commissioned and plan_id and commissioned != plan_id:
                    continue
                if unit not in registered and unit not in new:
                    label = _field(data, selector.get("label", "summary"))
                    new[unit] = GrowthEvidence(
                        registration=event.event_id, registered_minute=event.world_minute,
                        commission_task_id=str(data.get("commission_task_id") or "") if commissioned == plan_id else "",
                        subject=str(label) if isinstance(label, (str, int, float)) else "",
                    )
                continue
            if not event.character_action or unit not in registered:
                continue
            distinct = rules[index].get("distinct_by")
            witness = _field(data, distinct) if distinct else event.event_id
            observed = witnesses.setdefault(unit, set())
            if not isinstance(witness, (str, int, float)) or witness in observed:
                continue
            observed.add(witness)
            evidence = registered[unit]
            evidence.use_event_ids.append(event.event_id)
            if evidence.first_use is None:
                evidence.first_use = event.event_id
                evidence.first_use_minute = event.world_minute
            if first_used is None:
                first_used = evidence
            if len(observed) >= rules[index].get("minimum_uses", 1):
                evidence.outcome = event.event_id
                return evidence
        registered.update(new)
    return first_used or next(iter(registered.values()), GrowthEvidence())
