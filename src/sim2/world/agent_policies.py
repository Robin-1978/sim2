"""World-neutral fallback policies for Agent roles.

Content packages may replace these with stricter wording, but an authored world
that omits prompt files must still receive the Agent/Platform boundary.
"""

from __future__ import annotations


from collections.abc import Collection
from importlib.resources import files

import yaml


_DEFAULTS = yaml.safe_load(files("sim2.world").joinpath("agent_policies.yaml").read_text(encoding="utf-8"))
ROLE_POLICIES = _DEFAULTS["systems"]
PROTOCOLS = _DEFAULTS["protocols"]
PLATFORM_RULES = _DEFAULTS["platform_rules"]
ROLE_OBJECTIVES = _DEFAULTS["objectives"]
OBJECTIVE_FIELDS = {"objective", "completion_evidence"}


def default_role_policy(role: str) -> str:
    return ROLE_POLICIES.get(str(role), "Submit one valid declarative intent or wait.")


def role_policy_text(prompt: dict, role: str, *, profile: str | None = None) -> str:
    settings = prompt.get("agent_prompt", prompt) if isinstance(prompt, dict) else {}
    policies = settings.get("role_policies", {}) if isinstance(settings, dict) else {}
    return str(policies.get(profile) or policies.get(role) or default_role_policy(role))


def default_protocol(role: str) -> list[str]:
    return list(PROTOCOLS.get(str(role), []))


def role_protocol(prompt: dict, role: str, *, fallback_role: str | None = None) -> list[str]:
    settings = prompt.get("agent_prompt", prompt)
    lines = (settings.get("protocol") or {}).get(role) if isinstance(settings, dict) else None
    if lines is None and fallback_role:
        lines = (settings.get("protocol") or {}).get(fallback_role) if isinstance(settings, dict) else None
    if lines is None:
        return default_protocol(fallback_role or role)
    if not isinstance(lines, list) or any(not isinstance(line, str) or not line.strip() for line in lines):
        raise ValueError(f"agent_prompt.protocol.{role} must be a list of nonempty instructions")
    return lines or default_protocol(fallback_role or role)


def agent_objective_errors(prompt: dict, configured_roles: Collection[str] = ()) -> list[str]:
    settings = prompt.get("agent_prompt", prompt)
    objectives = settings.get("objectives", {}) if isinstance(settings, dict) else {}
    if not isinstance(objectives, dict) or objectives.keys() - {"roles", "tasks"}:
        return ["agent_prompt.objectives must map roles and tasks to objectives"]
    errors = []
    def check_policy(path: str, policy: object) -> None:
        if (not isinstance(policy, dict) or policy.keys() != OBJECTIVE_FIELDS
                or any(not isinstance(value, str) or not 0 < len(value.strip()) <= 400 for value in policy.values())):
            errors.append(f"{path} requires objective and completion_evidence (up to 400 characters each)")

    for group, policies in objectives.items():
        path = f"agent_prompt.objectives.{group}"
        if not isinstance(policies, dict):
            errors.append(f"{path} must be a mapping keyed by role")
            continue
        for role, policy in policies.items():
            role_path = f"{path}.{role}"
            if role not in ROLE_OBJECTIVES and role not in configured_roles:
                errors.append(f"{role_path} must name a known role")
            elif group == "roles":
                check_policy(role_path, policy)
            elif not isinstance(policy, dict) or not policy:
                errors.append(f"{role_path} must map exact task keys to objectives")
            else:
                for key, task_policy in policy.items():
                    if not isinstance(key, str) or not 0 < len(key.strip()) <= 100:
                        errors.append(f"{role_path} contains an invalid task key")
                    else:
                        check_policy(f"{role_path}.{key}", task_policy)
    return errors


def objective_contract(prompt: dict, role: str, task: str, *, completion: str = "single", profile: str | None = None) -> dict:
    settings = prompt.get("agent_prompt", prompt) if isinstance(prompt, dict) else {}
    objectives = settings.get("objectives", {}) if isinstance(settings, dict) else {}
    role_goal, role_evidence = ROLE_OBJECTIVES[role]
    roles = objectives.get("roles", {})
    role_policy = roles.get(profile, roles.get(role, {}))
    role_goal = role_policy.get("objective", role_goal)
    role_evidence = role_policy.get("completion_evidence", role_evidence)
    task_goal, evidence = (_DEFAULTS["structural_objective"] if completion == "structural"
                           else _DEFAULTS["task_objectives"].get(role, {}).get(task, (role_goal, role_evidence)))
    tasks = objectives.get("tasks", {})
    task_policy = tasks.get(profile, {}).get(task, tasks.get(role, {}).get(task, {}))
    return {"role_objective": role_goal, "objective": task_policy.get("objective", task_goal),
            "completion_evidence": task_policy.get("completion_evidence", evidence)}


def objective_instructions(contract: dict) -> str:
    current = f"Current objective: {contract['objective']} Completion evidence: {contract['completion_evidence']}"
    if contract["role_objective"] == contract["objective"]:
        return current
    return f"Role objective: {contract['role_objective']} {current}"


def default_platform_rules(role: str) -> list[str]:
    return list(PLATFORM_RULES.get(str(role), []))


def task_text(role: str, task_type: str, *, completion: str = "single") -> str:
    rules = _DEFAULTS["task_text"].get(role, {})
    instruction = rules.get("exact", {}).get(task_type)
    if instruction is None:
        instruction = next((text for prefix, text in rules.get("prefixes", {}).items()
                            if task_type.startswith(prefix)), None)
    instruction = instruction or rules.get("completion", {}).get(completion)
    return f"Task type: {task_type}. {instruction or rules.get('default', _DEFAULTS['default_task_text'])}"
