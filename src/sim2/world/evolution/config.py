"""Author friendly evolution configuration.

World authors should describe *when* a world-level consumer is needed and
what it may submit.  The runtime still uses the more explicit event-wake
policy internally, but that representation is compiled at bootstrap time.
"""

from __future__ import annotations

import copy
import re
from typing import Any

from ...dsl.expressions import parse_expression, reference_paths
from ..growth_evidence import validate_evidence
from .agent_roles import normalize_agent_roles, role_enabled, workflow_roles
from .observation import validate_observation_stage


_DURATION = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([mhdw])\s*$", re.IGNORECASE)
_UNIT_MINUTES = {"m": 1, "h": 60, "d": 1440, "w": 10080}
# One decision view per evaluated character is the per-window cost, so the
# configurable cohort is capped to keep a window evaluation bounded.
STAGNATION_CHARACTER_CAP = 64
_RUNTIME_EVENTS = {
    "civilization.milestone",
    "entity.created",
    "definition.registered",
    "behavior.registered",
    "institution.proposed",
    "institution.activated",
    "institution.revised",
    "institution.ledger_entry",
    "institution.allocation_completed",
    "resource.safety_low",
    "world.location.created",
    "world.resource.created",
    "world.stagnation",
    "story.beat.activated",
}


def duration_minutes(value: Any) -> int:
    """Parse a strict duration such as ``7d`` or an integer minute count."""

    if value is None or value == "":
        raise ValueError("duration is required")
    if isinstance(value, bool):
        raise ValueError("duration must be a number of minutes or include m/h/d/w")
    if isinstance(value, (int, float)):
        return max(0, int(value))
    match = _DURATION.match(str(value))
    if not match:
        raise ValueError(f"invalid duration {value!r}; use minutes or m/h/d/w such as 7d")
    return max(0, int(float(match.group(1)) * _UNIT_MINUTES[match.group(2).lower()]))


def _event_name(value: Any) -> str:
    return str(value or "").strip()


def _group_id(event_types: list[str], role: str, index: int) -> str:
    base = next(iter(event_types), f"wake_{index}")
    safe = re.sub(r"[^a-z0-9]+", "_", base.casefold()).strip("_") or f"wake_{index}"
    return f"{safe}_{role}"


def _stagnation(value: Any) -> dict[str, Any]:
    """Compile the author-facing ``stagnation`` section.

    ``window`` is how long the whole world may go without any character
    gaining a new executable option before Platform publishes a
    ``world.stagnation`` event.  ``max_interval`` caps how rarely the event is
    repeated while the same stagnation persists (the spacing doubles from one
    window up to this cap).  ``max_characters`` bounds how many characters are
    evaluated per window; building a decision view per character is the cost
    that grows with the population, so a larger roster is covered by a
    rotating cohort instead of a full sweep.
    """

    if not isinstance(value, dict):
        raise ValueError("stagnation must be an object with a window")
    unknown = sorted(str(key) for key in value if key not in {"window", "max_interval", "max_characters", "progress_event_types", "growth"})
    if unknown:
        raise ValueError("unknown stagnation field(s): " + ", ".join(unknown) + "; use window, max_interval, max_characters, progress_event_types, growth")
    if value.get("window") in (None, ""):
        raise ValueError("stagnation.window is required, for example 1d")
    window = duration_minutes(value["window"])
    if window <= 0:
        raise ValueError("stagnation.window must be positive")
    max_interval = duration_minutes(value["max_interval"]) if value.get("max_interval") not in (None, "") else max(window, _UNIT_MINUTES["w"])
    if max_interval < window:
        raise ValueError("stagnation.max_interval must not be shorter than stagnation.window")
    compiled: dict[str, Any] = {"window_minutes": window, "max_interval_minutes": max_interval}
    growth = str(value.get("growth") or "option").strip().casefold()
    if growth not in {"option", "structural"}:
        raise ValueError("stagnation.growth must be option or structural")
    compiled["growth"] = growth
    if value.get("max_characters") not in (None, ""):
        count = value["max_characters"]
        if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= STAGNATION_CHARACTER_CAP:
            raise ValueError(f"stagnation.max_characters must be an integer from 1 to {STAGNATION_CHARACTER_CAP}")
        compiled["max_characters"] = count
    progress_event_types = value.get("progress_event_types")
    if progress_event_types is not None:
        if isinstance(progress_event_types, str):
            progress_event_types = [progress_event_types]
        if not isinstance(progress_event_types, (list, tuple)) or not progress_event_types:
            raise ValueError("stagnation.progress_event_types must be one event name or a non-empty list")
        names = [str(item).strip() for item in progress_event_types]
        if any(not name or name.endswith("*") for name in names):
            raise ValueError("stagnation.progress_event_types entries must be exact non-empty event names")
        compiled["progress_event_types"] = list(dict.fromkeys(names))
    return compiled


def _director_gaps(value: Any, targets: list[str]) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise ValueError("director.gaps must be a list")
    result = []
    seen = set()
    for spec in value:
        if not isinstance(spec, dict) or set(spec) - {"id", "label", "events", "within", "count", "distinct_by", "targets", "when", "match", "observe", "observation_choice", "settle_for"}:
            raise ValueError("invalid director.gaps entry")
        key, label = spec.get("id"), spec.get("label")
        if not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", key) or key in seen:
            raise ValueError("director gap ids must be unique identifiers")
        if not isinstance(label, str) or not label.strip():
            raise ValueError("director gap requires a label")
        events, cells = spec.get("events"), spec.get("targets")
        if not isinstance(events, list) or not events or any(not isinstance(event, str) or not event for event in events):
            raise ValueError("director gap requires event types")
        if not isinstance(cells, list) or not cells or any(cell not in targets for cell in cells):
            raise ValueError("director gap targets must be configured Director cells")
        count, within = spec.get("count", 1), duration_minutes(spec.get("within", "2d"))
        if type(count) is not int or not 1 <= count <= 12 or within <= 0:
            raise ValueError("director gap requires 1–12 observations and a positive window")
        distinct = spec.get("distinct_by")
        if distinct is not None and (not isinstance(distinct, str) or not re.fullmatch(r"\w+", distinct)):
            raise ValueError("director gap distinct_by must name an event field")
        match = spec.get("match", {})
        if not isinstance(match, dict) or any(
            not isinstance(field, str) or type(expected) not in (str, int, float, bool)
            for field, expected in match.items()
        ):
            raise ValueError("director gap match must map event field names to scalar values")
        condition = spec.get("when")
        if condition is not None:
            if not isinstance(condition, str) or any(not path.startswith("world.") for path in reference_paths(parse_expression(condition))):
                raise ValueError("director gap conditions read world properties only")
        if "observation_choice" in spec:
            choice = spec["observation_choice"]
            if "observe" not in spec or not isinstance(choice, str) or not 1 <= len(choice.strip()) <= 320:
                raise ValueError("director observation_choice requires an observation and 1–320 characters")
        if "observe" in spec:
            observation = spec["observe"]
            if not isinstance(observation, dict):
                raise ValueError("director gap observe must be an object")
            stages = observation.get("then", [])
            if not isinstance(stages, list) or len(stages) > 4:
                raise ValueError("director gap observe.then must contain up to four receipt stages")
            for stage in [{k: v for k, v in observation.items() if k != "then"}, *stages]:
                validate_observation_stage(stage)
        settle_for = duration_minutes(spec["settle_for"]) if "settle_for" in spec else 0
        if not 0 <= settle_for < within:
            raise ValueError("director gap settle_for must leave time within its observation window")
        seen.add(key)
        result.append({**spec, "count": count, "within_minutes": within, "settle_for_minutes": settle_for})
    return result


def _director(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("director must be an object")
    if "instruction" in value:
        raise ValueError("put Director instructions in agent_prompt.protocol.director")
    unknown = sorted(str(key) for key in value if key not in {"cadence", "window", "targets", "max_cell_units", "saturation", "kickoff", "context_properties", "context_events", "context_residents", "context_relations", "behavior_action", "evidence", "followups", "narrative_direction", "replan_on", "gaps", "autonomous_agenda", "agenda_max_active", "agenda_followups", "growth_task"})
    if unknown:
        raise ValueError("unknown director field(s): " + ", ".join(unknown))
    cadence = duration_minutes(value.get("cadence", "1d"))
    window = duration_minutes(value.get("window", "3d"))
    if cadence <= 0 or window < cadence:
        raise ValueError("director.window must be at least one cadence")
    agenda = value.get("autonomous_agenda", False)
    agenda_max = value.get("agenda_max_active", 8)
    if type(agenda) is not bool:
        raise ValueError("director.autonomous_agenda must be a boolean")
    if type(agenda_max) is not int or not 2 <= agenda_max <= 12:
        raise ValueError("director.agenda_max_active must be between 2 and 12")
    agenda_followups = value.get("agenda_followups", {})
    if (not isinstance(agenda_followups, dict) or set(agenda_followups) - {"intervention", "chronicle"}
            or any(not isinstance(binding, dict) or set(binding) != {"role", "task"}
                   or any(not isinstance(item, str) or not item.strip() for item in binding.values())
                   for binding in agenda_followups.values())):
        raise ValueError("director.agenda_followups must bind phases to a declared role and task")
    growth_task = value.get("growth_task")
    if growth_task is not None and (
        not isinstance(growth_task, dict) or set(growth_task) != {"role", "task"}
        or any(not isinstance(item, str) or not item.strip() for item in growth_task.values())
    ):
        raise ValueError("director.growth_task must name a declared role and structural task")
    narrative_direction = value.get("narrative_direction", False)
    if type(narrative_direction) is not bool:
        raise ValueError("director.narrative_direction must be a boolean")
    max_cell_units = value.get("max_cell_units", 0)
    if isinstance(max_cell_units, bool) or not isinstance(max_cell_units, int) or max_cell_units < 0:
        raise ValueError("director.max_cell_units must be a non-negative integer")
    saturation = str(value.get("saturation") or "idle").strip().casefold()
    if saturation != "idle":
        raise ValueError("director.saturation must be idle")
    kickoff = value.get("kickoff", False)
    if not isinstance(kickoff, bool):
        raise ValueError("director.kickoff must be a boolean")
    raw_context = value.get("context_properties", [])
    if isinstance(raw_context, str):
        raw_context = [raw_context]
    if not isinstance(raw_context, (list, tuple)):
        raise ValueError("director.context_properties must be a list")
    context_properties = [str(item).strip() for item in raw_context if str(item).strip()]
    context_events = value.get("context_events", [])
    if not isinstance(context_events, list) or any(not isinstance(item, str) or not item.strip() for item in context_events):
        raise ValueError("director.context_events must be a list of event types")
    if narrative_direction and not context_events:
        raise ValueError("director.narrative_direction requires context_events for grounding")
    replan_on = value.get("replan_on", [])
    if not isinstance(replan_on, list) or any(not isinstance(item, str) or not item.strip() for item in replan_on):
        raise ValueError("director.replan_on must be a list of event types")
    context_residents = value.get("context_residents", 0)
    if type(context_residents) is not int or not 0 <= context_residents <= 8:
        raise ValueError("director.context_residents must be an integer from 0 to 8")
    context_relations = value.get("context_relations", [])
    if not isinstance(context_relations, list) or any(not isinstance(item, str) or not item.strip() for item in context_relations):
        raise ValueError("director.context_relations must name relationship types")
    raw_targets = value.get("targets", ["place", "verb", "social", "rule"])
    if isinstance(raw_targets, str):
        raw_targets = [raw_targets]
    if not isinstance(raw_targets, (list, tuple)) or not raw_targets:
        raise ValueError("director.targets must be a non-empty list")
    targets = [str(item).strip().casefold() for item in raw_targets]
    allowed = {"place", "verb", "social", "rule", "resource"}
    unknown_targets = sorted(set(targets) - allowed)
    if unknown_targets:
        raise ValueError("director.targets has unknown targets: " + ", ".join(unknown_targets))
    gaps = _director_gaps(value.get("gaps", []), targets)
    if gaps and not narrative_direction:
        raise ValueError("director.gaps requires narrative_direction")
    evidence = value.get("evidence", {})
    followups = value.get("followups", {})
    if not isinstance(evidence, dict) or set(evidence) - set(targets):
        raise ValueError("director.evidence must be keyed by a selected target cell")
    for spec in evidence.values():
        validate_evidence(spec)
    if not isinstance(followups, dict) or set(followups) - set(evidence):
        raise ValueError("director.followups must refer to a cell with configured evidence")
    compiled_followups = {}
    for cell, review in followups.items():
        if (not isinstance(review, dict) or set(review) - {"after", "for", "task", "max_reviews", "observe_after_first_use"}
                or review.get("for") not in ("god", "story") or not isinstance(review.get("task"), str)
                or not review["task"].strip()):
            raise ValueError("director.followups requires a role (god or story) and a task contract")
        delay = duration_minutes(review.get("after", 0))
        if delay >= window:
            raise ValueError("director.followups.after must be shorter than the plan window")
        reviews = review.get("max_reviews", 1)
        if type(reviews) is not int or not 1 <= reviews <= 4:
            raise ValueError("director.followups.max_reviews must be between 1 and 4")
        observation = duration_minutes(review.get("observe_after_first_use", 0))
        if not 0 <= observation <= window:
            raise ValueError("director.followups.observe_after_first_use must fit the plan window")
        compiled_followups[cell] = {
            "after_minutes": delay, "role": review["for"], "task": review["task"], "max_reviews": reviews,
            **({"observe_after_first_use": observation} if observation else {}),
        }
    behavior_action = value.get("behavior_action")
    if behavior_action is not None and (
        not isinstance(behavior_action, str) or not behavior_action.strip() or "verb" not in targets
    ):
        raise ValueError("director.behavior_action requires an Action id and the verb target")
    return {
        "cadence_minutes": cadence,
        "window_minutes": window,
        "targets": list(dict.fromkeys(targets)),
        **({"autonomous_agenda": True, "agenda_max_active": agenda_max} if agenda else {}),
        **({"agenda_followups": agenda_followups} if agenda_followups else {}),
        **({"growth_task": growth_task} if growth_task else {}),
        **({"narrative_direction": True} if narrative_direction else {}),
        **({"replan_on": list(dict.fromkeys(item.strip() for item in replan_on))} if replan_on else {}),
        "max_cell_units": int(max_cell_units),
        "saturation": saturation,
        "kickoff": bool(kickoff),
        "context_properties": list(dict.fromkeys(context_properties)),
        **({"context_relations": context_relations} if context_relations else {}),
        **({"context_residents": context_residents} if context_residents else {}),
        **({"context_events": list(dict.fromkeys(item.strip() for item in context_events))} if context_events else {}),
        **({"evidence": evidence} if evidence else {}),
        **({"gaps": gaps} if gaps else {}),
        **({"followups": compiled_followups} if followups else {}),
        **({"behavior_action": behavior_action.strip()} if behavior_action else {}),
    }


def _validate_behavior_constraints(task_type: str, contract: dict[str, Any]) -> None:
    spec = contract["behavior_constraints"]
    label = f"contract {task_type}.behavior_constraints"
    if (
        contract.get("required_definition_type") != "behavior"
        or not isinstance(spec, dict)
        or set(spec) != {"action_id", "parameters", "entry_conditions", "cooldown_minutes"}
    ):
        raise ValueError(f"{label} requires a behavior contract with action_id, parameters, entry_conditions and cooldown_minutes")
    if not isinstance(spec["action_id"], str) or not spec["action_id"].strip():
        raise ValueError(f"{label}.action_id must name an Action")
    if not isinstance(spec["parameters"], dict) or any(
        not isinstance(values, list) or not values or any(type(value) not in (str, int, float, bool) for value in values)
        for values in spec["parameters"].values()
    ):
        raise ValueError(f"{label}.parameters must map parameter names to non-empty lists of scalar values")
    if not isinstance(spec["entry_conditions"], list) or any(not isinstance(item, str) or not item.strip() for item in spec["entry_conditions"]):
        raise ValueError(f"{label}.entry_conditions must be a list of predicates")
    if type(spec["cooldown_minutes"]) is not int or spec["cooldown_minutes"] < 0:
        raise ValueError(f"{label}.cooldown_minutes must be a non-negative integer")


def _limits(value: Any) -> dict[str, Any]:
    """Validate the limits this runtime consumes and preserve author metadata."""

    if not isinstance(value, dict):
        raise ValueError("limits must be an object")
    compiled = {str(key): item for key, item in value.items()}
    if value.get("max_ready_god_tasks") is not None:
        count = value["max_ready_god_tasks"]
        if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 64:
            raise ValueError("limits.max_ready_god_tasks must be an integer from 1 to 64")
        compiled["max_ready_god_tasks"] = count
    for flag in ("continue_during_cooldown", "manual_without_model", "manual_provider_opt_in"):
        if flag in value and not isinstance(value[flag], bool):
            raise ValueError(f"limits.{flag} must be a boolean")
    if "generated_action_pacing" in value:
        pacing = value["generated_action_pacing"]
        if not isinstance(pacing, dict) or pacing.keys() - {"resident_cooldown", "social_milestone_once"}:
            raise ValueError("limits.generated_action_pacing accepts resident_cooldown and social_milestone_once")
        once = pacing.get("social_milestone_once", False)
        if type(once) is not bool:
            raise ValueError("limits.generated_action_pacing.social_milestone_once must be a boolean")
        compiled["generated_action_pacing"] = {
            "resident_cooldown": duration_minutes(pacing["resident_cooldown"]) if "resident_cooldown" in pacing else 0,
            "social_milestone_once": once,
        }
    return compiled


def _distinct_keys(value: Any, index: int) -> list[str]:
    """Normalize ``distinct_by`` into a list of event payload keys."""

    if value is None or value == "":
        return []
    keys = [value] if isinstance(value, str) else value
    if not isinstance(keys, (list, tuple)) or not all(isinstance(item, str) and item.strip() for item in keys):
        raise ValueError(f"wake {index + 1} distinct_by must be an event field name or a list of field names")
    return list(dict.fromkeys(item.strip() for item in keys))


def _contract(spec: dict[str, Any], event_types: list[str], minimum: int) -> dict[str, Any]:
    """Compile the small author-facing fields into the internal contract."""

    result: dict[str, Any] = {}
    tools = spec.get("tools", spec.get("allowed_tools"))
    if isinstance(tools, str):
        tools = [tools]
    if isinstance(tools, list):
        result["allowed_tools"] = [str(item) for item in tools if str(item).strip()]
    for source, target in (
        ("purpose", "purpose"),
        ("result", "required_result"),
        ("required_result", "required_result"),
        ("definition_type", "required_definition_type"),
        ("assign_to", "assign_to"),
    ):
        if spec.get(source) and target not in result:
            result[target] = (
                [str(item) for item in spec[source]]
                if source == "assign_to" and isinstance(spec[source], list)
                else str(spec[source])
            )
    if spec.get("require_story_outcome") is not None:
        result["require_story_outcome"] = bool(spec.get("require_story_outcome"))
    evidence = spec.get("evidence_sources")
    if evidence is None:
        # An event in a compact wake is already a persisted fact.  The
        # platform counts it; authors do not need to repeat this selector.
        evidence = [{"event_types": event_types}]
    elif isinstance(evidence, dict):
        evidence = [evidence]
    if isinstance(evidence, list):
        result["evidence_sources"] = [dict(item) for item in evidence if isinstance(item, dict)]
    result["minimum_evidence"] = max(1, int(spec.get("count", spec.get("minimum_evidence", minimum)) or minimum))
    return result


def normalize_evolution_config(value: dict[str, Any] | None) -> dict[str, Any]:
    """Compile world Agent declarations, cadence and event wakes."""

    raw = copy.deepcopy(value or {})
    if not isinstance(raw, dict):
        raise ValueError("evolution configuration must be an object")
    nested = raw.get("evolution")
    if isinstance(nested, dict):
        root = nested
        wrapper = raw
    else:
        root = raw
        wrapper = None
    legacy_keys = {"schedule", "reflection_cadence_minutes", "event_wake_policy"}
    legacy = sorted(legacy_keys.intersection(root))
    if legacy:
        raise ValueError(
            "evolution uses retired fields " + ", ".join(legacy)
            + "; use top-level cadence and wakes instead"
        )
    if "roles" in root:
        raise ValueError("evolution.roles is retired; declare Agent workflows in evolution.agent_roles")
    known = {"cadence", "wakes", "triggers", "limits", "stagnation", "contracts", "director", "agent_roles"}
    unknown = sorted(str(key) for key in root if key not in known)
    if unknown:
        raise ValueError("unknown evolution field(s): " + ", ".join(unknown))
    root["agent_roles"] = normalize_agent_roles(root.get("agent_roles", {}))
    for name, profile in root["agent_roles"].items():
        for task, runtime in profile.get("task_runtime", {}).items():
            if "every" in runtime:
                runtime["every"] = duration_minutes(runtime["every"])
                if runtime["every"] <= 0:
                    raise ValueError(f"agent_roles.{name}.task_runtime.{task}.every must be positive")
    workflows = workflow_roles(root)
    workflow_aliases = {name: workflow for workflow, name in workflows.items()}
    if "stagnation" in root:
        root["stagnation"] = _stagnation(root["stagnation"])
    if "director" in root:
        root["director"] = _director(root["director"])
        for followup in root["director"].get("followups", {}).values():
            contract = (root.get("contracts") or {}).get(followup["task"]) if isinstance(root.get("contracts"), dict) else None
            if not isinstance(contract, dict) or not contract.get("tools") or not contract.get("result"):
                raise ValueError("director followup must name a contract with tools and result")
        if binding := root["director"].get("growth_task"):
            role = workflow_aliases.get(binding["role"], binding["role"])
            profile = root["agent_roles"].get(workflows.get(role), {})
            if profile.get("task_runtime", {}).get(binding["task"], {}).get("completion") != "structural":
                raise ValueError("director.growth_task must refer to a configured structural completion profile")
            binding["role"] = role
        for phase, binding in root["director"].get("agenda_followups", {}).items():
            expected = {"intervention": "god", "chronicle": "story"}[phase]
            role = workflow_aliases.get(binding["role"], binding["role"])
            contracts = root.get("contracts") or {}
            contract = contracts.get(binding["task"]) if isinstance(contracts, dict) else None
            if role != expected or role not in workflows or not isinstance(contract, dict):
                raise ValueError(f"director.agenda_followups.{phase} requires a declared {expected} workflow and task contract")
            binding["role"] = role
    if "limits" in root:
        root["limits"] = _limits(root["limits"])
    if "contracts" in root:
        contracts = root.get("contracts")
        if not isinstance(contracts, dict):
            raise ValueError("contracts must be an object keyed by task type")
        allowed = {
            "tools", "purpose", "result", "assign_to", "required_definition_type",
            "require_story_outcome", "require_resident_assignee", "bind_registered_relationship", "evidence_sources", "continuation", "growth_kind",
            "required_content", "stages", "max_proposals", "max_tool_calls", "max_read_tool_calls", "behavior_constraints",
            "projection", "event_overrides",
        }
        for task_type, contract in contracts.items():
            if not isinstance(contract, dict):
                raise ValueError(f"contract {task_type} must be an object")
            unknown_contract = sorted(str(key) for key in contract if key not in allowed)
            if unknown_contract:
                raise ValueError(
                    f"contract {task_type} has unknown field(s): " + ", ".join(unknown_contract)
                )
            if contract.get("tools") is not None and not isinstance(contract.get("tools"), list):
                raise ValueError(f"contract {task_type}.tools must be a list")
            if "projection" in contract and contract["projection"] not in ("agenda_obstacle",):
                raise ValueError(f"contract {task_type}.projection is unknown")
            overrides = contract.get("event_overrides", {})
            if not isinstance(overrides, dict) or len(overrides) > 12:
                raise ValueError(f"contract {task_type}.event_overrides must name event types")
            for event, values in overrides.items():
                if (not isinstance(event, str) or not event.strip() or not isinstance(values, dict)
                        or set(values) - {"tools", "system_policy", "max_iterations", "max_read_tool_calls"}):
                    raise ValueError(f"contract {task_type}.event_overrides has an invalid profile")
                if "tools" in values and (not isinstance(values["tools"], list)
                        or any(not isinstance(tool, str) for tool in values["tools"])):
                    raise ValueError(f"contract {task_type}.event_overrides.tools must list operation names")
                if "system_policy" in values and (not isinstance(values["system_policy"], str)
                        or not values["system_policy"].strip() or len(values["system_policy"]) > 2000):
                    raise ValueError(f"contract {task_type}.event_overrides.system_policy needs bounded text")
                for key, minimum in (("max_iterations", 1), ("max_read_tool_calls", 0)):
                    if key in values and (type(values[key]) is not int or not minimum <= values[key] <= 64):
                        raise ValueError(f"contract {task_type}.event_overrides.{key} is outside the supported range")
            if contract.get("assign_to") is not None and not isinstance(contract.get("assign_to"), list):
                raise ValueError(f"contract {task_type}.assign_to must be a list")
            if "require_resident_assignee" in contract and not isinstance(contract["require_resident_assignee"], bool):
                raise ValueError(f"contract {task_type}.require_resident_assignee must be a boolean")
            if "bind_registered_relationship" in contract and not isinstance(contract["bind_registered_relationship"], bool):
                raise ValueError(f"contract {task_type}.bind_registered_relationship must be a boolean")
            if contract.get("required_content") is not None and not isinstance(contract.get("required_content"), dict):
                raise ValueError(f"contract {task_type}.required_content must be an object")
            if contract.get("behavior_constraints") is not None:
                _validate_behavior_constraints(task_type, contract)
            if contract.get("stages") is not None and not isinstance(contract.get("stages"), list):
                raise ValueError(f"contract {task_type}.stages must be a list")
            if contract.get("max_proposals") is not None:
                limit = contract.get("max_proposals")
                if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
                    raise ValueError(f"contract {task_type}.max_proposals must be a positive integer")
            if contract.get("max_tool_calls") is not None:
                limit = contract.get("max_tool_calls")
                if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
                    raise ValueError(f"contract {task_type}.max_tool_calls must be a positive integer")
            if contract.get("max_read_tool_calls") is not None:
                limit = contract.get("max_read_tool_calls")
                if type(limit) is not int or limit < 0:
                    raise ValueError(f"contract {task_type}.max_read_tool_calls must be a non-negative integer")

    cadence = root.get("cadence") if isinstance(root.get("cadence"), dict) else {}
    cadence_known = {"reflection", "innovation"}
    unknown_cadence = sorted(str(key) for key in cadence if key not in cadence_known)
    if unknown_cadence:
        raise ValueError("unknown cadence field(s): " + ", ".join(unknown_cadence) + "; use reflection, innovation or agent_roles.<role>.task_runtime.<task>.every")
    schedule: dict[str, int] = {}
    if cadence:
        reflection = cadence.get("reflection")
        innovation = cadence.get("innovation")
        if reflection is not None:
            schedule["agent_reflection_minutes"] = duration_minutes(reflection)
        if innovation is not None:
            schedule["agent_innovation_minutes"] = duration_minutes(innovation)

    wakes = root.get("wakes") or []
    if isinstance(wakes, dict):
        wakes = [wakes]
    if isinstance(wakes, list):
        policy = dict(root.get("event_wake_policy") or {})
        consumers = dict(policy.get("consumers") or {})
        for index, raw_spec in enumerate(wakes):
            if not isinstance(raw_spec, dict):
                continue
            known_wake = {"priority_events", "id", "on", "for", "count", "every", "tools", "purpose", "result", "evidence_sources", "external", "definition_type", "assign_to", "manual_only", "distinct_by", "require_story_outcome", "task"}
            unknown_wake = sorted(str(key) for key in raw_spec if key not in known_wake)
            if unknown_wake:
                raise ValueError(
                    f"wake {index + 1} has unknown field(s): " + ", ".join(unknown_wake)
                    + "; use id, on, for, count, every, distinct_by, tools, purpose, result, evidence_sources, manual_only, require_story_outcome"
                )
            role = str(raw_spec.get("for", "") or "").strip()
            role = workflow_aliases.get(role, role)
            if role in root["agent_roles"] and "tasks" in root["agent_roles"][role]:
                raise ValueError(f"wake {index + 1} for {role} must be declared in that role's task events")
            # YAML 1.1 parsers (including PyYAML's safe loader) treat an
            # unquoted ``on`` mapping key as boolean ``True``. Accept that
            # spelling so a compact world file stays portable.
            event = raw_spec.get("on", raw_spec.get(True))
            events = [event] if isinstance(event, str) else list(event or [])
            event_types = [_event_name(item) for item in events if _event_name(item)]
            if not role:
                raise ValueError(f"wake {index + 1} is missing for")
            if not event_types:
                raise ValueError(f"wake {index + 1} is missing on")
            consumer = dict(consumers.get(role) or {})
            if role in {"agent_decision", "agent_reflection"}:
                consumer["actor_scoped"] = True
            direct = list(consumer.get("direct_event_types") or [])
            groups = list(consumer.get("event_groups") or [])
            manual_events = list(consumer.get("manual_event_types") or [])
            count = max(1, int(raw_spec.get("count", 1) or 1))
            cooldown = duration_minutes(raw_spec["every"]) if raw_spec.get("every") is not None else 0
            priority = raw_spec.get("priority_events", [])
            if (not isinstance(priority, list) or any(event not in event_types for event in priority)
                    or priority and (cooldown <= 0 or count != 1 or "distinct_by" in raw_spec)):
                raise ValueError("priority_events requires subscribed events, a cooldown and a single receipt")
            contract_fields = {"tools", "purpose", "result", "evidence_sources", "definition_type", "assign_to", "require_story_outcome"}
            prefixes = [item[:-1] for item in event_types if item.endswith("*")]
            exact_events = [item for item in event_types if not item.endswith("*")]
            if prefixes:
                consumer["direct_task_type_prefixes"] = list(dict.fromkeys(
                    [str(item) for item in (consumer.get("direct_task_type_prefixes") or [])] + prefixes
                ))
            distinct_by = _distinct_keys(raw_spec.get("distinct_by"), index)
            task_type = raw_spec.get("task")
            contract = _contract(raw_spec, event_types, count)
            if task_type is not None:
                if not isinstance(task_type, str) or task_type not in (root.get("contracts") or {}) or prefixes or contract_fields.intersection(raw_spec):
                    raise ValueError(f"wake {index + 1}.task must reference one configured contract and use exact events")
                configured = root["contracts"][task_type]
                contract.update(configured)
                if "tools" in configured:
                    contract["allowed_tools"] = list(configured["tools"])
            has_contract = task_type is not None or any(key in raw_spec for key in contract_fields) or count > 1 or cooldown > 0 or bool(distinct_by)
            manual_only = bool(raw_spec.get("manual_only"))
            if has_contract and exact_events:
                group = {
                    "id": str(raw_spec.get("id") or _group_id(event_types, role, index)),
                    "event_types": exact_events,
                    "minimum_events": count,
                    "cooldown_minutes": cooldown,
                    **({"priority_events": priority} if priority else {}),
                    "agent_contract": contract,
                }
                if task_type:
                    group["task_type"] = task_type
                if distinct_by:
                    group["distinct_by"] = distinct_by
                groups.append(group)
            elif not manual_only:
                # A manual-only event is admitted by explicit producers
                # (see ``manual_event_types``); listing it as a direct event
                # would also let the automatic fan-out wake the consumer.
                direct.extend(exact_events)
            if manual_only:
                manual_events.extend(exact_events)
            consumer["direct_event_types"] = list(dict.fromkeys(str(item) for item in direct))
            consumer["manual_event_types"] = list(dict.fromkeys(str(item) for item in manual_events))
            if groups:
                consumer["event_groups"] = groups
            # Compact wakes name their source event directly.  It may be
            # emitted by an Action, a rule, or a runtime subsystem; the
            # explicit event name is the author's source declaration.
            external = list(consumer.get("external_event_types") or [])
            external.extend(
                item for item in exact_events
                if bool(raw_spec.get("external")) or item in _RUNTIME_EVENTS
            )
            consumer["external_event_types"] = list(dict.fromkeys(str(item) for item in external))
            consumers[role] = consumer
        policy["consumers"] = consumers
        root["event_wake_policy"] = policy
    if not role_enabled(root, "agent_reflection"):
        schedule.pop("agent_reflection_minutes", None)
        schedule.pop("agent_innovation_minutes", None)
    if schedule:
        root["schedule"] = schedule
    else:
        root.pop("schedule", None)
    root.pop("cadence", None)
    root.pop("wakes", None)
    if wrapper is not None:
        wrapper["evolution"] = root
        return wrapper
    return root

