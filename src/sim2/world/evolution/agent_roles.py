"""Authoring and lookup for declarative world Agent roles."""

from __future__ import annotations

import re
from graphlib import TopologicalSorter
from typing import Any

from ...dsl.expressions import parse_expression, reference_paths
from ..agent_tools import AGENDA_TOOLS, ROLE_HISTORY_TOOL, ROLE_RESULT_TOOL, TOOL_DEFINITIONS
from ..visibility import public_event as public_role_source
from .project import PROJECT_TOOL, normalize_project_profile

WORKFLOWS = {
    "resident_turn": "agent_decision", "resident_review": "agent_reflection", "world_agenda": "director",
    "world_buildout": "god", "world_chronicle": "story",
}

_ID = re.compile(r"[a-z][a-z0-9_]{0,47}")
_EVENT = re.compile(r"[a-zA-Z0-9_-]+(?:[.:][a-zA-Z0-9_-]+)*")
_TYPES = ("string", "integer", "number", "boolean")
TASK_LIMITS = {
    "max_iterations": (1, 64), "max_tool_calls": (1, 64), "max_read_tool_calls": (0, 64),
    "max_context_chars": (512, 131072), "default_iterations": (1, 64),
}
WORLD_READ_TOOLS = frozenset({"inspect_entity", "read_public_record", "query_history", "query_knowledge_gaps", "preview_behavior"})


def _declarations(evolution: dict[str, Any]) -> dict[str, Any]:
    return evolution.get("evolution", evolution).get("agent_roles", {})


def configured_roles(evolution: dict[str, Any]) -> dict[str, Any]:
    return {name: entry for name, entry in _declarations(evolution).items() if "tasks" in entry}


def workflow_roles(evolution: dict[str, Any]) -> dict[str, str]:
    defaults: dict[str, str] = {}
    for name, entry in _declarations(evolution).items():
        if key := WORKFLOWS.get(entry.get("workflow")):
            if name == key or key not in defaults:
                defaults[key] = name
    return defaults


def workflow_key(evolution: dict[str, Any], name: str) -> str:
    return WORKFLOWS.get(_declarations(evolution).get(name, {}).get("workflow"), name)


def workflow_instance(evolution: dict[str, Any], name: str) -> str:
    key = workflow_key(evolution, name)
    return key if workflow_roles(evolution).get(key) == name else name


def workflow_profile(evolution: dict[str, Any], workflow_role: str) -> tuple[str, dict[str, Any]]:
    declarations = _declarations(evolution)
    name = workflow_role if workflow_role in declarations else workflow_roles(evolution).get(workflow_role, workflow_role)
    return name, _declarations(evolution).get(name, {})


def actor_workflow(evolution: dict[str, Any], actor: dict[str, Any], workflow: str) -> str:
    key = WORKFLOWS[workflow]
    name = (actor.get("agent_roles") or {}).get(workflow, key)
    return workflow_instance(evolution, name)


def actor_role_errors(evolution: dict[str, Any], actor: dict[str, Any]) -> list[str]:
    bindings = actor.get("agent_roles", {})
    if not isinstance(bindings, dict):
        return ["agent_roles must map resident workflows to role IDs"]
    declarations = _declarations(evolution)
    return [f"agent_roles.{workflow} must name a declared {workflow} role"
            for workflow, role in bindings.items()
            if workflow not in ("resident_turn", "resident_review") or not isinstance(role, str)
            or declarations.get(role, {}).get("workflow") != workflow]


def task_binding(evolution: dict[str, Any], reference: str) -> tuple[str, str] | None:
    named_role, separator, task = reference.partition("/")
    if not separator:
        task = reference
    candidates = [name for name, profile in _declarations(evolution).items()
                  if (not separator or named_role == name) and "workflow" in profile
                  and (task in profile.get("task_runtime", {}) or task in profile.get("task_tools", {}))]
    return (workflow_instance(evolution, candidates[0]), task) if len(candidates) == 1 else None


def role_tools(evolution: dict[str, Any], role: str, task_type: str = "") -> list[str]:
    workflow = workflow_key(evolution, role)
    if workflow in WORKFLOWS.values():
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
        if profile.get("workflow") == "world_buildout" and options.get("completion") == "structural"
    ]
    return candidates[0] if len(candidates) == 1 else None


def agenda_followup(evolution: dict[str, Any], phase: str) -> dict[str, str] | None:
    root = evolution.get("evolution", evolution)
    binding = root.get("director", {}).get("agenda_followups", {}).get(phase)
    return binding if binding and role_enabled(evolution, binding["role"]) else None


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
        if "planning" in definition:
            planning = normalize_project_profile(definition["planning"])
            definition["planning"] = planning
            has_actor = definition.get("workflow") in ("resident_turn", "resident_review")
            if has_actor != (planning["scope"] == "actor"):
                raise ValueError(f"{path}.planning.scope must match the workflow's actor scope")
            if planning.get("review_task") in (definition.get("tasks") or {}):
                raise ValueError(f"{path}.planning.review_task conflicts with an event task")
        if "workflow" in definition:
            _object(definition, path, {"objective", "instructions", "workflow", "tools", "task_tools", "world_read_tools", "task_runtime", "source_policy", "allow_multiple_submissions", "planning"}, {"objective", "workflow", "tools"})
            workflow = definition["workflow"]
            if not isinstance(workflow, str) or workflow not in WORKFLOWS:
                raise ValueError(f"{path}.workflow must name a registered workflow")
            if role in WORKFLOWS.values() and role != WORKFLOWS[workflow]:
                raise ValueError(f"{path} conflicts with a different workflow key")
            names = definition["tools"]
            available = AGENDA_TOOLS | {PROJECT_TOOL} if workflow == "world_agenda" else TOOL_DEFINITIONS.keys() - AGENDA_TOOLS - {ROLE_HISTORY_TOOL, ROLE_RESULT_TOOL}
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
                        if workflow not in ("world_buildout", "world_chronicle"):
                            raise ValueError(f"{path}.task_runtime.{task}.every requires a world buildout or chronicle workflow")
                        continue
                    if key == "completion":
                        if number not in ("structural", "single"):
                            raise ValueError(f"{path}.task_runtime.{task}.completion is unknown")
                        if number == "structural" and workflow != "world_buildout":
                            raise ValueError(f"{path}.task_runtime.{task}.completion requires a world buildout workflow")
                        continue
                    if type(number) is not int or not TASK_LIMITS[key][0] <= number <= TASK_LIMITS[key][1]:
                        raise ValueError(f"{path}.task_runtime.{task}.{key} is outside the supported range")
            if "source_policy" in definition and definition["source_policy"] != "eligible_story_event":
                raise ValueError(f"{path}.source_policy is unknown")
            if "allow_multiple_submissions" in definition and type(definition["allow_multiple_submissions"]) is not bool:
                raise ValueError(f"{path}.allow_multiple_submissions must be a boolean")
            if "instructions" in definition:
                definition["instructions"] = _text(definition["instructions"], f"{path}.instructions", 600)
            definition["objective"] = _text(definition["objective"], f"{path}.objective", 400)
            continue
        if role in WORKFLOWS.values():
            raise ValueError(f"{path} conflicts with a workflow key")
        _object(definition, path, {"objective", "instructions", "tasks", "planning"}, {"objective", "tasks"})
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
    required = {"objective", "completion", "events", "inputs", "outputs"}
    _object(spec, path, required | {"history_limit"}, required)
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
