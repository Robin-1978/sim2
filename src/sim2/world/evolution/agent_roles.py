"""Authoring and lookup for declarative world Agent roles."""

from __future__ import annotations

import re
from copy import deepcopy
from graphlib import TopologicalSorter
from typing import Any

from jsonschema import Draft202012Validator

from ...dsl.expressions import parse_expression, reference_paths
from ..agent_tools import ROLE_HISTORY_TOOL, ROLE_RESULT_TOOL, TOOL_DEFINITIONS
from ..visibility import public_event as public_role_source
from .project import PROJECT_PROFILE_SCHEMA, PROJECT_TOOL, normalize_project_profile
from .prompt_sections import DEFAULT_PROMPT_SECTIONS, PROMPT_SECTION_NAMES

AGENT_PROFILES = {
    "decision": "agent_decision",
    "reflection": "agent_reflection",
    "planning": "planning",
    "structure": "structure",
    "narrative": "narrative",
}
PROFILE_ALIASES = {
    "agent_decision": "decision",
    "resident_turn": "decision",
    "agent_reflection": "reflection",
    "resident_review": "reflection",
    **{name: name for name in AGENT_PROFILES},
}
WORKFLOW_VIEWS = {
    "agent_decision": "resident", "agent_reflection": "resident",
    "planning": "world", "structure": "world", "narrative": "narrative",
}
WORKFLOW_PROMPT_PROFILES = {name: name for name in AGENT_PROFILES.values()}
WORKFLOW_VIEWS_VALUES = tuple(sorted(set(WORKFLOW_VIEWS.values())))
WORKFLOW_PROMPT_PROFILE_VALUES = tuple(sorted(set(WORKFLOW_PROMPT_PROFILES.values())))

_ID = re.compile(r"[a-z][a-z0-9_]{0,47}")
_EVENT = re.compile(r"[a-zA-Z0-9_-]+(?:[.:][a-zA-Z0-9_-]+)*")
_TYPES = ("string", "integer", "number", "boolean")
TASK_LIMITS = {
    "max_iterations": (1, 64), "max_tool_calls": (1, 64), "max_read_tool_calls": (0, 64),
    "max_context_chars": (512, 131072), "default_iterations": (1, 64),
}
ROLE_DISPATCH_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "before_tick": {"type": "boolean"},
        "max_per_pass": {"type": "integer", "minimum": 1, "maximum": 64},
        "max_pending": {"type": "integer", "minimum": 1, "maximum": 64},
    },
}
ROLE_EVIDENCE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "chapter_notices": {"type": "boolean"},
        "relationship_receipts": {"type": "boolean"},
        "trigger_limit": {"type": "integer", "minimum": 1, "maximum": 16},
    },
}
_ROLE_OPTION_VALIDATORS = {name: Draft202012Validator(schema) for name, schema in (
    ("dispatch", ROLE_DISPATCH_SCHEMA), ("evidence", ROLE_EVIDENCE_SCHEMA),
)}
WORLD_READ_TOOLS = frozenset({"inspect_entity", "read_public_record", "query_history", "query_knowledge_gaps", "preview_behavior"})


_TOOL_LIST = {"type": "array", "items": {"type": "string", "enum": sorted(TOOL_DEFINITIONS)}}
_ROLE_COMMON = {
    "objective": {"type": "string", "minLength": 1, "maxLength": 400},
    "instructions": {"type": "string", "minLength": 1, "maxLength": 600},
    "planning": PROJECT_PROFILE_SCHEMA, "dispatch": ROLE_DISPATCH_SCHEMA,
}
_WORKFLOW_FIELDS = {
    "profile": {"enum": list(AGENT_PROFILES)}, "tools": _TOOL_LIST,
    "default": {"type": "boolean"},
    "view": {"enum": list(WORKFLOW_VIEWS_VALUES)},
    "prompt_profile": {"enum": list(WORKFLOW_PROMPT_PROFILE_VALUES)},
    "prompt_sections": {
        "type": "array", "minItems": 1, "maxItems": len(PROMPT_SECTION_NAMES), "uniqueItems": True,
        "items": {"enum": list(PROMPT_SECTION_NAMES)},
    },
    "max_context_chars": {"type": "integer", "minimum": TASK_LIMITS["max_context_chars"][0],
                           "maximum": TASK_LIMITS["max_context_chars"][1]},
    "task_tools": {"type": "object", "maxProperties": 24, "additionalProperties": _TOOL_LIST},
    "world_read_tools": {"type": "array", "items": {"enum": sorted(WORLD_READ_TOOLS)}},
    "source_policy": {"const": "eligible_story_event"}, "allow_multiple_submissions": {"type": "boolean"},
    "evidence": ROLE_EVIDENCE_SCHEMA,
    "task_runtime": {"type": "object", "maxProperties": 24, "additionalProperties": {
        "type": "object", "additionalProperties": False, "properties": {
            **{name: {"type": "integer", "minimum": minimum, "maximum": maximum}
               for name, (minimum, maximum) in TASK_LIMITS.items()},
            "completion": {"enum": ["single", "structural"]}, "every": {"type": ["string", "integer"]},
        },
    }},
}
_TYPED_FIELDS = {"type": "object", "maxProperties": 8, "additionalProperties": {"enum": list(_TYPES)}}
_TASK_FIELDS = {
    "objective": {"type": "string", "minLength": 1, "maxLength": 500},
    "completion": {"type": "string", "minLength": 1, "maxLength": 500},
    "events": {"type": "array", "minItems": 1, "maxItems": 12, "items": {"type": "string", "maxLength": 128}},
    "inputs": {"type": "object", "additionalProperties": False, "properties": {"source": _TYPED_FIELDS, "world": _TYPED_FIELDS}},
    "outputs": {"type": "object", "minProperties": 1, "maxProperties": 8, "additionalProperties": {
        "type": "object", "additionalProperties": False, "required": ["description"],
        "properties": {key: {"type": "string", "minLength": 1, "maxLength": 240} for key in ("description", "when")},
    }},
    "history_limit": {"type": "integer", "minimum": 0, "maximum": 4},
}
_TASK_REQUIRED = set(_TASK_FIELDS) - {"history_limit"}
_EVENT_FIELDS = {"tasks": {"type": "object", "minProperties": 1, "maxProperties": 12, "additionalProperties": {
    "type": "object", "properties": _TASK_FIELDS, "required": sorted(_TASK_REQUIRED), "additionalProperties": False,
}}}


def agent_roles_schema() -> dict[str, Any]:
    return deepcopy({"type": "object", "maxProperties": 24,
        "propertyNames": {"pattern": r"^[a-z][a-z0-9_]{0,47}$"},
        "additionalProperties": {
            "type": "object", "properties": {**_ROLE_COMMON, **_WORKFLOW_FIELDS, **_EVENT_FIELDS},
            "required": ["objective"], "additionalProperties": False,
            "if": {"required": ["profile"]},
            "then": {"required": ["tools"], "not": {"required": ["tasks"]}},
            "else": {"required": ["tasks"], "not": {"anyOf": [{"required": [key]} for key in _WORKFLOW_FIELDS]}},
        },
    })


def _declarations(evolution: dict[str, Any]) -> dict[str, Any]:
    return evolution.get("evolution", evolution).get("agent_roles", {})


def configured_roles(evolution: dict[str, Any]) -> dict[str, Any]:
    return {name: entry for name, entry in _declarations(evolution).items() if "tasks" in entry}


def workflow_roles(evolution: dict[str, Any]) -> dict[str, str]:
    defaults: dict[str, str] = {}
    explicit: dict[str, str] = {}
    declarations = _declarations(evolution)
    for name, entry in sorted(declarations.items()):
        if key := AGENT_PROFILES.get(entry.get("profile")):
            if name == key or key not in defaults:
                defaults[key] = name
            if entry.get("default") is True:
                explicit[key] = name
    director_role = (evolution.get("evolution", evolution).get("director") or {}).get("role")
    if isinstance(director_role, str) and declarations.get(director_role, {}).get("profile") == "planning":
        explicit["planning"] = director_role
    return {**defaults, **explicit}


def validate_workflow_defaults(evolution: dict[str, Any]) -> None:
    """Require a single declared default for each shared capability in new packages."""

    declarations = _declarations(evolution)
    director_role = (evolution.get("director") or {}).get("role")
    for profile in AGENT_PROFILES:
        roles = [name for name, entry in declarations.items() if entry.get("profile") == profile]
        if len(roles) < 2:
            continue
        selected = {name for name in roles if declarations[name].get("default") is True}
        if profile == "planning" and director_role in roles:
            selected.add(director_role)
        if len(selected) != 1:
            raise ValueError(f"agent_roles: profile {profile} requires exactly one default role among {', '.join(sorted(roles))}")


def workflow_role(evolution: dict[str, Any], workflow: str) -> str | None:
    """Return the configured role that provides one workflow capability."""

    profile = PROFILE_ALIASES.get(workflow, workflow)
    key = AGENT_PROFILES.get(profile, profile)
    return workflow_roles(evolution).get(key)


def workflow_actor_ids(evolution: dict[str, Any], *workflows: str) -> frozenset[str]:
    """Resolve configured non-character consumers by workflow capability."""

    profiles = {PROFILE_ALIASES.get(workflow, workflow) for workflow in workflows}
    return frozenset(
        role for role, declaration in _declarations(evolution).items()
        if declaration.get("profile") in profiles
    )


def workflow_key(evolution: dict[str, Any], name: str) -> str:
    declaration = _declarations(evolution).get(name, {})
    if "tasks" in declaration:
        return "configured"
    profile = declaration.get("profile") or PROFILE_ALIASES.get(name, name)
    return AGENT_PROFILES.get(profile, profile)


def role_has_workflow(evolution: dict[str, Any], role: str, workflow: str) -> bool:
    """Check a registered identity against its declared capability."""

    profile = PROFILE_ALIASES.get(workflow, workflow)
    return profile in AGENT_PROFILES and _declarations(evolution).get(role, {}).get("profile") == profile


def wake_consumers(declaration: dict[str, Any]) -> tuple[str, ...]:
    wake = declaration.get("wake", declaration.get("wake_roles"))
    if isinstance(wake, str):
        wake = [wake]
    if not isinstance(wake, (list, tuple)):
        return ()
    return tuple(consumer.strip() for consumer in wake if isinstance(consumer, str) and consumer.strip())


def has_narrative_wake(evolution: dict[str, Any], consumers: tuple[str, ...]) -> bool:
    return any(role_has_workflow(evolution, workflow_instance(evolution, consumer), "narrative") for consumer in consumers)


def workflow_instance(evolution: dict[str, Any], name: str) -> str:
    declarations = _declarations(evolution)
    if name in declarations:
        return name
    profile = PROFILE_ALIASES.get(name)
    key = AGENT_PROFILES.get(profile or workflow_key(evolution, name), workflow_key(evolution, name))
    return workflow_roles(evolution).get(key, name)


def workflow_profile(evolution: dict[str, Any], workflow_role: str) -> tuple[str, dict[str, Any]]:
    name = workflow_instance(evolution, workflow_role)
    return name, _declarations(evolution).get(name, {})


def workflow_view(evolution: dict[str, Any], role: str) -> str:
    """Resolve the configured model projection for a role's workflow."""

    _, profile = workflow_profile(evolution, role)
    return str(profile.get("view") or WORKFLOW_VIEWS.get(workflow_key(evolution, role), "resident"))


def workflow_prompt_profile(evolution: dict[str, Any], role: str) -> str:
    """Resolve prompt composition independently of the role's configured ID."""

    _, profile = workflow_profile(evolution, role)
    return str(profile.get("prompt_profile") or WORKFLOW_PROMPT_PROFILES.get(
        workflow_key(evolution, role), "agent_decision",
    ))


def workflow_prompt_sections(evolution: dict[str, Any], role: str) -> list[str]:
    """Return the configured projection order for this role's prompt profile."""

    _, profile = workflow_profile(evolution, role)
    configured = profile.get("prompt_sections")
    if configured:
        return list(configured)
    prompt_profile = workflow_prompt_profile(evolution, role)
    return list(DEFAULT_PROMPT_SECTIONS.get(prompt_profile, ()))


def workflow_context_chars(evolution: dict[str, Any], role: str, default: int = 16000) -> int:
    """Return the role's configured context ceiling, independent of its ID."""

    _, profile = workflow_profile(evolution, role)
    return int(profile.get("max_context_chars") or default)


def execution_mode(evolution: dict[str, Any], role: str) -> str:
    """Classify a role by runtime mechanics rather than by its configured ID."""

    key = workflow_key(evolution, role)
    return "actor" if key in {"agent_decision", "agent_reflection"} else "service"


def role_dispatch(evolution: dict[str, Any], role: str) -> dict[str, Any]:
    return workflow_profile(evolution, role)[1].get("dispatch", {})


def actor_workflow(evolution: dict[str, Any], actor: dict[str, Any], workflow: str) -> str:
    profile = PROFILE_ALIASES.get(workflow, workflow)
    key = AGENT_PROFILES.get(profile, profile)
    name = (actor.get("agent_roles") or {}).get(workflow, key)
    return workflow_instance(evolution, name)


def actor_role_errors(evolution: dict[str, Any], actor: dict[str, Any]) -> list[str]:
    bindings = actor.get("agent_roles", {})
    if not isinstance(bindings, dict):
        return ["agent_roles must map resident workflows to role IDs"]
    declarations = _declarations(evolution)
    return [f"agent_roles.{workflow} must name a role with the {workflow} profile"
            for workflow, role in bindings.items()
            if workflow not in ("resident_turn", "resident_review") or not isinstance(role, str)
            or declarations.get(role, {}).get("profile") != PROFILE_ALIASES[workflow]]


def task_binding(evolution: dict[str, Any], reference: str) -> tuple[str, str] | None:
    named_role, separator, task = reference.partition("/")
    if not separator:
        task = reference
    candidates = [name for name, profile in _declarations(evolution).items()
                  if (not separator or named_role == name) and "profile" in profile
                  and (task in profile.get("task_runtime", {}) or task in profile.get("task_tools", {}))]
    return (workflow_instance(evolution, candidates[0]), task) if len(candidates) == 1 else None


def role_tools(evolution: dict[str, Any], role: str, task_type: str = "") -> list[str]:
    workflow = workflow_key(evolution, role)
    if workflow in AGENT_PROFILES.values():
        profile = workflow_profile(evolution, role)[1]
        tools = profile.get("tools", [])
        restricted = profile.get("task_tools", {}).get(task_type)
        granted = tools if restricted is None else [name for name in tools if name in restricted]
        planning = profile.get("planning") or {}
        if planning.get("review_task") == task_type and PROJECT_TOOL in granted:
            return [PROJECT_TOOL]
        return [name for name in granted if name != PROJECT_TOOL or planning.get("scope") == "actor"]
    profile = configured_roles(evolution).get(role, {})
    planning = profile.get("planning") or {}
    if planning.get("review_task") == task_type:
        return [PROJECT_TOOL]
    return role_task_tools(role_task(evolution, role, task_type))


def project_profiles(evolution: dict[str, Any]) -> dict[str, dict]:
    return {workflow_instance(evolution, name): profile["planning"]
            for name, profile in _declarations(evolution).items() if "planning" in profile}


def world_read_tools(evolution: dict[str, Any], role: str) -> list[str]:
    profile = workflow_profile(evolution, role)[1]
    return profile.get("world_read_tools", [])


def planning_role(evolution: dict[str, Any]) -> str | None:
    root = evolution.get("evolution", evolution)
    selected = (root.get("director") or {}).get("role")
    if selected is not None:
        return selected if role_has_workflow(evolution, selected, "planning") else None
    return workflow_role(evolution, "planning")


def role_task_runtime(evolution: dict[str, Any], role: str, task_type: str) -> dict[str, Any]:
    profile = workflow_profile(evolution, role)[1]
    return profile.get("task_runtime", {}).get(task_type, {})


def growth_task(evolution: dict[str, Any]) -> dict[str, str] | None:
    root = evolution.get("evolution", evolution)
    declared = root.get("director", {}).get("growth_task")
    if declared:
        return declared if role_enabled(evolution, declared["role"]) else None
    # A single configured structural task is an unambiguous recipient.
    candidates = [
        {"role": workflow_instance(evolution, role), "task": task}
        for role, profile in _declarations(evolution).items()
        for task, options in profile.get("task_runtime", {}).items()
        if profile.get("profile") == "structure" and options.get("completion") == "structural"
    ]
    return candidates[0] if len(candidates) == 1 else None


def runtime_provider_roles(evolution: dict[str, Any]) -> tuple[str, ...]:
    return tuple(_declarations(evolution))


def bind_workflow_providers(evolution: dict[str, Any], providers: dict[str, Any]) -> dict[str, Any]:
    return {
        workflow_instance(evolution, name): providers[name]
        for name in _declarations(evolution) if name in providers
    }


def role_enabled(evolution: dict[str, Any], role: str) -> bool:
    """Check a runtime workflow key or a declared event-driven role ID."""

    return bool(workflow_profile(evolution, role)[1])


def result_event_type(role: str, task: str) -> str:
    return f"role.result.{role}.{task}"


def role_task(evolution: dict[str, Any], role: str, task: str) -> dict[str, Any] | None:
    return (configured_roles(evolution).get(role, {}).get("tasks") or {}).get(task)


def role_task_tools(task: dict[str, Any] | None) -> list[str]:
    if task is None:
        return []
    return [ROLE_HISTORY_TOOL, ROLE_RESULT_TOOL] if task["history_limit"] else [ROLE_RESULT_TOOL]


def role_wake_targets(evolution: dict[str, Any], event_type: str, payload: dict[str, Any]) -> list[tuple[str, str]]:
    targets = [(role, task) for role, entry in configured_roles(evolution).items()
               for task, spec in entry["tasks"].items() if event_type in spec["events"]]
    return targets if targets and public_role_source({**payload, "event_type": event_type}) else []


def role_task_id(role: str, task: str, event_id: int) -> str:
    return f"role:{role}:{task}:{event_id}"


def _object(value: Any, path: str, fields: set[str], required: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict) or value.keys() - fields or required - value.keys():
        raise ValueError(f"{path} requires {sorted(required)} and permits {sorted(fields)}")
    return value


def _mapping(value: Any, path: str, *, limit: int, empty: bool = False) -> dict[str, Any]:
    if (not isinstance(value, dict) or len(value) > limit or (not empty and not value)
            or any(not isinstance(key, str) or not _ID.fullmatch(key) for key in value)):
        raise ValueError(f"{path} must map snake_case identifiers with at most {limit} entries")
    return value


def _text(value: Any, path: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{path} must be nonempty text of at most {limit} characters")
    return value.strip()


def normalize_agent_roles(value: Any) -> dict[str, Any]:
    roles = _mapping(value, "agent_roles", limit=24, empty=True)
    graph = TopologicalSorter()
    for role, definition in roles.items():
        path = f"agent_roles.{role}"
        if role in {"world_builder", "player", "system"}:
            raise ValueError(f"{path} is reserved by the Platform")
        if not isinstance(definition, dict):
            raise ValueError(f"{path} must be an object")
        for key, validator in _ROLE_OPTION_VALIDATORS.items():
            if key in definition and (error := next(validator.iter_errors(definition[key]), None)):
                field = ".".join([path, key, *map(str, error.absolute_path)])
                raise ValueError(f"{field}: {error.message}")
        for key in ("max_per_pass", "max_pending"):
            if key in definition.get("dispatch", {}):
                definition["dispatch"][key] = int(definition["dispatch"][key])
        if "trigger_limit" in definition.get("evidence", {}):
            definition["evidence"]["trigger_limit"] = int(definition["evidence"]["trigger_limit"])
        if "planning" in definition:
            planning = normalize_project_profile(definition["planning"])
            definition["planning"] = planning
            has_actor = definition.get("profile") in ("decision", "reflection")
            if has_actor != (planning["scope"] == "actor"):
                raise ValueError(f"{path}.planning.scope must match the agent profile's actor scope")
            if planning.get("review_task") in (definition.get("tasks") or {}):
                raise ValueError(f"{path}.planning.review_task conflicts with an event task")
        if "profile" in definition:
            _object(definition, path, _ROLE_COMMON.keys() | _WORKFLOW_FIELDS.keys(), {"objective", "profile", "tools"})
            if "default" in definition and type(definition["default"]) is not bool:
                raise ValueError(f"{path}.default must be a boolean")
            agent_profile = definition["profile"]
            if not isinstance(agent_profile, str) or agent_profile not in AGENT_PROFILES:
                raise ValueError(f"{path}.profile must name a registered profile")
            names = definition["tools"]
            available = TOOL_DEFINITIONS.keys() - {ROLE_HISTORY_TOOL, ROLE_RESULT_TOOL}
            if not isinstance(names, list) or any(not isinstance(name, str) or name not in available for name in names):
                raise ValueError(f"{path}.tools must list operations supported by its workflow")
            if (PROJECT_TOOL in names) != ("planning" in definition):
                raise ValueError(f"{path}.planning and the {PROJECT_TOOL} grant must be declared together")
            definition["tools"] = list(dict.fromkeys(names))
            world_reads = definition.get("world_read_tools", [])
            if (not isinstance(world_reads, list) or
                    any(not isinstance(name, str) or name not in WORLD_READ_TOOLS or name not in names
                        for name in world_reads)):
                raise ValueError(f"{path}.world_read_tools must select granted read tools supporting world scope")
            if world_reads:
                definition["world_read_tools"] = list(dict.fromkeys(world_reads))
            tasks = definition.get("task_tools", {})
            if not isinstance(tasks, dict) or len(tasks) > 24:
                raise ValueError(f"{path}.task_tools must map up to 24 task names to tool lists")
            for task, tools in tasks.items():
                if (not isinstance(task, str) or len(task) > 128 or not _EVENT.fullmatch(task)
                        or not isinstance(tools, list)
                        or any(not isinstance(name, str) or name not in names for name in tools)):
                    raise ValueError(f"{path}.task_tools must select a subset of role tools for each task")
                tasks[task] = list(dict.fromkeys(tools))
            runtime = definition.get("task_runtime", {})
            if not isinstance(runtime, dict) or len(runtime) > 24:
                raise ValueError(f"{path}.task_runtime must map up to 24 task names to session limits")
            for task, limits in runtime.items():
                if not isinstance(task, str) or len(task) > 128 or not _EVENT.fullmatch(task):
                    raise ValueError(f"{path}.task_runtime requires exact task names")
                _object(limits, f"{path}.task_runtime.{task}", set(TASK_LIMITS) | {"completion", "every"}, set())
                for key, number in limits.items():
                    if key == "every":
                        if agent_profile not in ("structure", "narrative"):
                            raise ValueError(f"{path}.task_runtime.{task}.every requires a structure or narrative profile")
                        continue
                    if key == "completion":
                        if number not in ("structural", "single"):
                            raise ValueError(f"{path}.task_runtime.{task}.completion is unknown")
                        if number == "structural" and agent_profile != "structure":
                            raise ValueError(f"{path}.task_runtime.{task}.completion requires a structure profile")
                        continue
                    if type(number) is not int or not TASK_LIMITS[key][0] <= number <= TASK_LIMITS[key][1]:
                        raise ValueError(f"{path}.task_runtime.{task}.{key} is outside the supported range")
            if "source_policy" in definition and (
                definition["source_policy"] != "eligible_story_event" or agent_profile != "narrative"
            ):
                raise ValueError(f"{path}.source_policy is only valid for the narrative profile")
            if "allow_multiple_submissions" in definition and type(definition["allow_multiple_submissions"]) is not bool:
                raise ValueError(f"{path}.allow_multiple_submissions must be a boolean")
            if "instructions" in definition:
                definition["instructions"] = _text(definition["instructions"], f"{path}.instructions", 600)
            definition["objective"] = _text(definition["objective"], f"{path}.objective", 400)
            continue
        _object(definition, path, _ROLE_COMMON.keys() | _EVENT_FIELDS.keys(), {"objective", "tasks"})
        definition["objective"] = _text(definition["objective"], f"{path}.objective", 400)
        if "instructions" in definition:
            definition["instructions"] = _text(definition["instructions"], f"{path}.instructions", 600)
        for task, spec in _mapping(definition["tasks"], f"{path}.tasks", limit=12).items():
            _normalize_task(spec, f"{path}.tasks.{task}")
            graph.add(result_event_type(role, task), *spec["events"])
    # A result must not create an endless chain of new source IDs.
    try:
        ordered = tuple(graph.static_order())
    except ValueError as exc:
        raise ValueError("agent_roles result subscriptions form a cycle") from exc
    known = {result_event_type(role, task) for role, entry in roles.items() for task in entry.get("tasks", {})}
    for event in ordered:
        if event.startswith("role.result.") and event not in known:
            raise ValueError(f"agent_roles subscribes to undeclared result {event}")
    return roles


def _normalize_task(spec: Any, path: str) -> None:
    _object(spec, path, set(_TASK_FIELDS), _TASK_REQUIRED)
    for key in ("objective", "completion"):
        spec[key] = _text(spec[key], f"{path}.{key}", 500)
    events = spec["events"]
    if (not isinstance(events, list) or not 1 <= len(events) <= 12 or any(
        not isinstance(event, str) or len(event) > 128 or not _EVENT.fullmatch(event)
        or not public_role_source({"event_type": event}) for event in events
    )):
        raise ValueError(f"{path}.events must list 1–12 exact public event types")
    spec["events"] = list(dict.fromkeys(events))
    history_limit = spec.setdefault("history_limit", 0)
    if type(history_limit) is not int or not 0 <= history_limit <= 4:
        raise ValueError(f"{path}.history_limit must be between 0 and 4")
    inputs = _object(spec["inputs"], f"{path}.inputs", {"source", "world"}, set())
    allowed = set()
    for scope in ("source", "world"):
        fields = _mapping(inputs.setdefault(scope, {}), f"{path}.inputs.{scope}", limit=8, empty=True)
        for name, field_type in fields.items():
            if field_type not in _TYPES:
                raise ValueError(f"{path}.inputs.{scope}.{name} type must be one of {_TYPES}")
            allowed.add(f"{scope}.{name}")
    for choice, spec_choice in _mapping(spec["outputs"], f"{path}.outputs", limit=8).items():
        choice_path = f"{path}.outputs.{choice}"
        _object(spec_choice, choice_path, {"description", "when"}, {"description"})
        spec_choice["description"] = _text(spec_choice["description"], f"{choice_path}.description", 240)
        if "when" in spec_choice:
            guard = _text(spec_choice["when"], f"{choice_path}.when", 240)
            unknown = set(reference_paths(parse_expression(guard))) - allowed
            if unknown:
                raise ValueError(f"{choice_path}.when references undeclared fields {sorted(unknown)}")
