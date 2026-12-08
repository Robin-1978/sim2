"""The state one decision view derives, replays and fills while it decides which behaviors to offer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, NamedTuple

from ...world.decision_facts import FreightFacts, RetailFacts

from ...world.behavior.estimator import BehaviorDurationEstimator
from ...world.schema import AttributeSchema


@dataclass
class DecisionFrame:
    """What one decision view derives from the agent and the current world."""

    agent_id: str
    agent: dict[str, Any]
    rules: dict[str, Any]
    world: dict[str, Any]
    calendar: dict[str, Any]
    recent_event_types: list[str]
    interaction_context: dict[str, Any]
    configured_context: dict[str, Any]
    bt_defs: dict[str, dict[str, Any]]
    action_defs: dict[str, dict[str, Any]]
    recipe_defs: dict[str, dict[str, Any]]
    estimator: BehaviorDurationEstimator
    catalog_ids: list[Any]
    state: dict[str, Any]
    location_id: Any
    safe_location_id: Any
    resource_node: dict[str, str] | None
    health_location_id: Any
    routes_from: Callable[[str | None], set[str]]
    attribute_schema: AttributeSchema
    mapped_areas: Any
    researched_sources: Any
    known_fact_keys: list[Any]
    research_sources: list[dict[str, Any]]
    current_location: dict[str, Any]
    participants: list[dict[str, Any]]
    validation_target: dict[str, Any] | None
    available: list[dict[str, Any]] = field(default_factory=list)
    blocked: list[dict[str, Any]] = field(default_factory=list)
    diagnostics: list[dict[str, Any]] = field(default_factory=list)
    behavior_history: dict[str, dict] | None = None


@dataclass
class Simulation:
    """A behavior replayed step by step against a copy of the agent."""

    agent: dict[str, Any]
    location: dict[str, Any]
    world: dict[str, Any]
    steps: list[str] = field(default_factory=list)
    costs: list[str] = field(default_factory=list)
    impacts: list[str] = field(default_factory=list)
    project_business: bool = False
    decision_facts: FreightFacts | RetailFacts | None = None
    business_steps: list[str] = field(default_factory=list)
    business_terms: list[str] = field(default_factory=list)
    successes: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    unavailable: bool = False
    unavailable_action: str = ""
    unavailable_reason: str | None = None
    elapsed_minutes: int = 0


class Guidance(NamedTuple):
    """How the model is told to choose targets and parameters for one behavior."""

    text: str
    required: bool
    options: list[dict[str, Any]]
    parameter_options: dict[str, list[dict[str, Any]]]
    source_parameter: Any
