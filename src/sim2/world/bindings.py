"""Resolve effect targets through a behavior tree's bindings.

A capability is generic; a behavior may bind it.  The binding can come from:

* an Agent parameter (``context.resource_id`` in a node, supplied by the
  submitted intent),
* a literal value in an Action node (``resource_id: stored_resource``), or
* a literal or parameterized binding on a nested Behavior node.

Admission checks (authorization and contested feasibility) run before the
activity starts, so they must see the same resolved target that execution
will use.  These helpers are deliberately independent of world content: they
only follow configured nodes and resolve ``context.*`` references.
"""

from __future__ import annotations

from typing import Any, Iterator

from .action_variants import bind_action_kind


CONTEXT_PREFIX = "context."


def context_parameter_name(value: Any) -> str | None:
    """Return the Agent parameter named by a context expression.

    Conditions use the explicit ``context.args.<name>`` form while effect
    shorthand historically used ``context.<name>``. Both name the same
    submitted parameter and must resolve identically in preview and runtime.
    """

    if not isinstance(value, str) or not value.startswith(CONTEXT_PREFIX):
        return None
    name = value.removeprefix(CONTEXT_PREFIX)
    if name.startswith("args."):
        name = name.removeprefix("args.")
    return name or None


def resolve_binding(value: Any, parameters: dict[str, Any], _seen: set[str] | None = None) -> Any:
    """Resolve every ``context.<name>`` reference in a configured value.

    A node parameter may itself point at another context name (for example a
    Travel node resolves ``context.resource_location_id`` while the effect
    receives that node parameter as ``context.location_id``).  Resolution is
    therefore recursive, with a guard against a self-referential binding.
    """

    if name := context_parameter_name(value):
        seen = set(_seen or ())
        if name in seen:
            return parameters.get(name)
        seen.add(name)
        resolved = parameters.get(name)
        if isinstance(resolved, str) and resolved.startswith(CONTEXT_PREFIX):
            return resolve_binding(resolved, parameters, seen)
        return resolved
    if isinstance(value, dict):
        return {key: resolve_binding(item, parameters, _seen) for key, item in value.items()}
    if isinstance(value, list):
        return [resolve_binding(item, parameters, _seen) for item in value]
    return value


def bind_node_parameters(parameters: dict[str, Any], scope: dict[str, Any]) -> dict[str, Any]:
    """Substitute a node's references in its caller scope, leaving runtime references intact."""
    if not scope:
        return dict(parameters)

    def bind(value: Any) -> Any:
        if name := context_parameter_name(value):
            return scope.get(name, value)
        if isinstance(value, dict):
            return {key: bind(item) for key, item in value.items()}
        if isinstance(value, list):
            return [bind(item) for item in value]
        return value

    return {key: bind(value) for key, value in parameters.items()}


def child_scope(scope: dict[str, Any], node: dict[str, Any]) -> dict[str, Any]:
    parameters = node.get("parameters", {})
    if not isinstance(parameters, dict):
        raise ValueError("subtree parameters must be an object")
    return scope | bind_node_parameters(parameters, scope) if parameters else scope


def iter_bound_action_nodes(
    behavior: dict[str, Any], definitions: dict[str, dict[str, Any]],
    *, bindings: dict[str, Any] | None = None, seen: set[str] | None = None,
) -> Iterator[dict[str, Any]]:
    """Walk each call site independently, including repeated calls to the same subtree."""
    def visit(
        nodes: list[Any], scope: dict[str, Any], ancestors: set[str],
    ) -> Iterator[dict[str, Any]]:
        for raw in nodes:
            node = raw if isinstance(raw, dict) else {"type": "behavior", "behavior_id": raw}
            kind = node.get("type")
            if kind == "action":
                yield {**node, "parameters": bind_node_parameters(node.get("parameters") or {}, scope)}
            elif kind in {"behavior", "subtree"}:
                nested_id = str(node.get("behavior_id"))
                if nested_id in definitions and nested_id not in ancestors:
                    nested = definitions[nested_id]
                    yield from visit(nested.get("nodes") or [], child_scope(scope, node), ancestors | {nested_id})
            else:
                yield from visit(node.get("children") or [], scope, ancestors)

    owner = str(behavior.get("id") or "")
    yield from visit(behavior.get("nodes") or [], bindings or {}, set(seen or ()) | {owner})


def target_parameter_keys(behavior: dict[str, Any], behavior_defs: dict[str, dict[str, Any]] | None = None) -> set[str]:
    """Return target fields from every configured BT control-flow node."""

    keys: set[str] = set()
    target_context_names = {"target_id", "patient_id", "protected_target_id", "counterparty_id", "listener_id"}
    for node in iter_bound_action_nodes(behavior, behavior_defs or {}):
        for key, value in node["parameters"].items():
            if isinstance(value, str) and value.startswith("context.") and value.removeprefix("context.") in target_context_names:
                keys.add(str(key))
    return keys

def iter_behavior_actions(
    behavior: dict[str, Any], action_defs: dict[str, dict[str, Any]],
    behavior_defs: dict[str, dict[str, Any]] | None = None, *,
    bindings: dict[str, Any] | None = None, seen: set[str] | None = None,
) -> Iterator[tuple[dict[str, Any], dict[str, Any]]]:
    for node in iter_bound_action_nodes(behavior, behavior_defs or {}, bindings=bindings, seen=seen):
        action = action_defs.get(str(node.get("action_id")))
        if action is not None:
            yield bind_action_kind(action, node["parameters"]), node["parameters"]


def iter_behavior_effects(
    behavior: dict[str, Any],
    action_defs: dict[str, dict[str, Any]],
    behavior_defs: dict[str, dict[str, Any]] | None = None,
    parameters: dict[str, Any] | None = None,
) -> Iterator[tuple[dict[str, Any], dict[str, Any]]]:
    """Yield ``(action, resolved_effect)`` in execution order.

    Node literals win over Agent parameters, while ``context.*`` references
    are resolved from the submitted parameters.  Callers that need to know
    whether an earlier step moves the actor to a target location can inspect
    the yielded effects in order.
    """

    supplied = parameters or {}
    for action, bindings in iter_behavior_actions(behavior, action_defs, behavior_defs):
        merged = supplied | {key: resolve_binding(value, supplied) for key, value in bindings.items()}
        for effect in action.get("effects", []) or []:
            if not isinstance(effect, dict):
                continue
            yield action, {key: resolve_binding(value, merged) for key, value in effect.items()}


def resolve_behavior_effect(
    behavior: dict[str, Any],
    effect_type: str,
    action_defs: dict[str, dict[str, Any]],
    behavior_defs: dict[str, dict[str, Any]] | None = None,
    parameters: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Return the first matching effect with node and Agent bindings applied."""

    wanted = str(effect_type or "").casefold()
    if not wanted:
        return None
    for _action, effect in iter_behavior_effects(behavior, action_defs, behavior_defs, parameters):
        if str(effect.get("type") or effect.get("op") or "").casefold() == wanted:
            return effect
    return None
