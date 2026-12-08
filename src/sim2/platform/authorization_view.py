"""Collect authorized facts for the shared World eligibility policy."""

from __future__ import annotations

from typing import Any

from ..infra.storage.store import WorldStore
from ..world.authorization import (
    DELEGATION_REVOCATION, REQUEST_DECISION, RESOURCE_ACCESS, VIOLATION_REVIEW,
    authorization_decision, behavior_authorization_spec,
)
from .targets import TargetResolver


def stewardship_targets(store: WorldStore, actor_id: str) -> list[str]:
    return store.repositories.entities.stewardship_targets(actor_id)


def _stewardship_map(store: WorldStore) -> dict[str, set[str]]:
    result: dict[str, set[str]] = {}
    for item in store.repositories.entities.list_relationships():
        if str(item.get("type") or "") != "stewardship":
            continue
        source = str(item.get("from") or "")
        target = str(item.get("to") or "")
        if source and target:
            result.setdefault(source, set()).add(target)
    return result


def authorization_for_behavior(
    store: WorldStore,
    agent: dict[str, Any],
    behavior: dict[str, Any],
    parameters: dict[str, Any] | None = None,
    *,
    rule_compiler: Any,
    request_id: str | None = None,
    delegation_id: str | None = None,
    decision: str | None = None,
    preview: bool = False,
) -> dict[str, Any]:
    """Project the current world into the pure evaluator for one behavior."""

    spec = behavior_authorization_spec(rule_compiler, behavior)
    actor_id = str(agent.get("id") or "")
    values = dict(parameters or {})
    if spec is not None and str(spec.get("mode") or RESOURCE_ACCESS) == RESOURCE_ACCESS:
        resolver = TargetResolver(store)
        bound = values.get("resource_id") or values.get("resource") or values.get("target") or ""
        bound_id = (resolver.canonical_id(bound) if bound else None) or str(bound or "")
        if bound_id:
            spec = behavior_authorization_spec(rule_compiler, behavior, target=bound_id)
    if spec is None:
        return {"available": True, "reasons": [], "mode": None, "rule_id": None, "authorization": None, "gated": False}
    stewardships = _stewardship_map(store)
    stewarded = stewardships.get(actor_id, set())
    mode = str(spec.get("mode") or RESOURCE_ACCESS)
    action_context: dict[str, Any] = {"target": spec.get("target"), "scope": spec.get("scope"), "decision": decision}
    repo = store.repositories.authorization
    required_selection = None
    selection_options: dict[str, list[str]] = {}

    if mode == REQUEST_DECISION:
        request_id = request_id or values.get("request_id")
        if request_id:
            request = repo.get_request(str(request_id))
        else:
            candidates = repo.list_requests(
                status="pending", target_ids=stewarded, exclude_requester=actor_id, limit=6,
            )
            own_requests = repo.list_requests(
                status="pending", requester_id=actor_id, target_ids=stewarded, limit=1,
            ) if not candidates else []
            request = next(iter(candidates or own_requests), None)
            if preview:
                legal = candidates
                if (decision or "approve") == "approve":
                    legal = [item for item in candidates
                             if not repo.active_delegation(item["requester"], item["target"], item["scope"])]
                request = next(iter(legal), request)
                selection_options["request_id"] = [str(item["request_id"]) for item in legal]
                if len(candidates) > 1:
                    required_selection = "request_id"
            else:
                action_context["request_choices"] = candidates
        action_context["request"] = request
        # A model may name the requester or target with its visible name.
        # Compare canonical identifiers so a valid approval is not rejected
        # merely because the prompt shows a visible name instead of a stable id.
        resolver = TargetResolver(store)
        proposed_subject = values.get("subject")
        proposed_target = values.get("target")
        action_context["proposed"] = {
            "subject": (resolver.canonical_id(proposed_subject) if proposed_subject else None) or proposed_subject,
            "target": (resolver.canonical_id(proposed_target) if proposed_target else None) or proposed_target,
            "scope": values.get("scope"),
        }
        if not decision:
            # The behavior's configured operation supplies the decision; when a
            # caller omits it an approval is assumed because that is the only
            # decision that creates a delegation.
            decision = "approve"
            action_context["decision"] = decision
    elif mode == DELEGATION_REVOCATION:
        delegation_id = delegation_id or values.get("delegation_id")
        if delegation_id:
            delegation = repo.get_delegation(str(delegation_id))
        else:
            candidates = repo.list_delegations(status="active", target_ids=stewarded, limit=6)
            owned = repo.list_delegations(status="active", source_id=actor_id, limit=1) if not candidates else []
            delegation = next(iter(candidates or owned), None)
            if preview:
                selection_options["delegation_id"] = [str(item["delegation_id"]) for item in candidates]
                if len(candidates) > 1:
                    required_selection = "delegation_id"
            else:
                action_context["delegation_choices"] = candidates
        action_context["delegation"] = delegation
    elif mode == VIOLATION_REVIEW:
        violation_id = str(values.get("violation_id") or "").strip()
        if violation_id:
            violation = store.repositories.contested.get_violation(violation_id)
        else:
            # A decision view has no concrete violation parameter yet.  Resolve
            # the first reviewable violation for this steward so the behavior
            # is visible as executable; submission still binds and checks the
            # explicit id.
            candidates = [item for item in store.repositories.contested.list_violations(
                statuses=("observed", "sanctioned"), limit=200,
            ) if str(item.get("target") or "") in stewarded]
            violation = next(iter(candidates), None)
            if preview:
                selection_options["violation_id"] = [str(item["violation_id"]) for item in candidates[:8]]
        action_context["violation"] = violation
        action_context["decision"] = str(values.get("decision") or "sanction")

    if mode == RESOURCE_ACCESS:
        delegation_source = actor_id
        delegation_target = action_context["target"]
        delegation_scope = action_context["scope"]
    else:
        request = action_context.get("request") or {}
        delegation_source = request.get("requester")
        delegation_target = request.get("target")
        delegation_scope = request.get("scope")
    delegations = []
    if delegation_source and delegation_target:
        filters = {"source_id": delegation_source, "target_id": delegation_target, "scope": delegation_scope or None}
        delegations = repo.list_delegations(status="active", **filters)
        if mode == RESOURCE_ACCESS and not delegations:
            delegations = repo.list_delegations(status="revoked", limit=1, **filters)
    world = {
        "stewardships": stewardships,
        "delegations": delegations,
        "restrictions": store.repositories.contested.list_restrictions(
            status="active", actor_id=actor_id, target_id=delegation_target, limit=500,
        ) if mode == RESOURCE_ACCESS and delegation_target else [],
        "minute": int(store.repositories.metadata.get("world_minute", 0) or 0),
    }
    result = authorization_decision(agent, {"behavior_id": str(behavior.get("id") or ""), "spec": spec}, action_context, world)
    result["gated"] = True
    if required_selection:
        result["required_selection"] = required_selection
    if selection_options:
        result["selection_options"] = selection_options
    return result
