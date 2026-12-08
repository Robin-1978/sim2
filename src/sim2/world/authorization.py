"""One pure authorization decision shared by view, preview and admission.

The evaluator is a decision function over plain data.  It never writes state,
emits events or reads a clock.  Platform projects the current authorization facts and owns the transaction.
"""

from __future__ import annotations

from typing import Any


RESOURCE_ACCESS = "resource_access"
REQUEST_DECISION = "request_decision"
DELEGATION_REVOCATION = "delegation_revocation"
VIOLATION_REVIEW = "violation_review"
ACCESS_DENIAL_REQUIRED = "access_denial_required"

APPROVAL_CHECK_ORDER = (
    "self_approval_forbidden",
    "missing_stewardship",
    "request_not_pending",
    "request_subject_mismatch",
    "request_target_mismatch",
    "request_scope_mismatch",
    "duplicate_delegation",
)


def _reason(code: str, *, attemptable: bool, rule_id: str, authority: dict[str, Any], message: str) -> dict[str, Any]:
    return {
        "type": str(code),
        "attemptable": bool(attemptable),
        "rule_id": str(rule_id),
        "authority": dict(authority),
        "message": str(message),
    }


def behavior_authorization_spec(rule_compiler: Any, behavior: dict[str, Any], *, target: str | None = None) -> dict[str, Any] | None:
    """Return the configured authorization rule that governs one behavior.

    A capability may bind different resources, each with its own stewardship
    rule.  When ``target`` is supplied, prefer the matching rule instead of
    returning the first rule for the behavior id.
    """

    if rule_compiler is None or not isinstance(behavior, dict):
        return None
    fallback: dict[str, Any] | None = None
    for raw in rule_compiler.all_rules():
        compiled = rule_compiler.compile(raw)
        effect = compiled.get("effect") or {}
        if str(effect.get("type") or "").casefold() != "authorization":
            continue
        if not rule_compiler.behavior_matches(raw, behavior):
            continue
        mode = str(effect.get("mode") or RESOURCE_ACCESS)
        rule_id = str(raw.get("id") or compiled.get("name") or "authorization")
        configured_authority = effect.get("authority") if isinstance(effect.get("authority"), dict) else {}
        default_type = "rule" if mode == RESOURCE_ACCESS else "institution"
        authority = {
            "type": str(configured_authority.get("type") or default_type),
            "id": str(configured_authority.get("id") or (rule_id if mode == RESOURCE_ACCESS else f"{mode}_authority")),
        }
        spec = {
            "rule_id": rule_id,
            "mode": mode,
            "target": str(effect.get("target") or ""),
            "scope": str(effect.get("scope") or ""),
            "authority": authority,
        }
        if target and spec["target"] and spec["target"] == target:
            return spec
        if not target and fallback is None:
            fallback = spec
    return fallback if not target else None


def _allow(spec: dict[str, Any], authorization: dict[str, Any] | None = None, **extra: Any) -> dict[str, Any]:
    return {
        "available": True,
        "reasons": [],
        "mode": spec.get("mode"),
        "rule_id": spec.get("rule_id"),
        "authorization": authorization,
        **extra,
    }


def _deny(spec: dict[str, Any], code: str, *, attemptable: bool = True, message: str, **extra: Any) -> dict[str, Any]:
    return {
        "available": False,
        "reasons": [
            _reason(
                code,
                attemptable=attemptable,
                rule_id=str(spec.get("rule_id") or "authorization"),
                authority=dict(spec.get("authority") or {"type": "rule", "id": spec.get("rule_id")}),
                message=message,
            )
        ],
        "mode": spec.get("mode"),
        "rule_id": spec.get("rule_id"),
        "authorization": None,
        **extra,
    }


def authorization_decision(agent: dict[str, Any], action: dict[str, Any], action_context: dict[str, Any], world: dict[str, Any]) -> dict[str, Any]:
    """Return the current eligibility for one authorization-gated action.

    ``action`` carries the configured spec.  ``action_context`` carries the
    concrete request/delegation/proposed values.  ``world`` carries the current
    stewardship and delegation projection plus ``minute``.
    """

    spec = dict(action.get("spec") or {})
    if not spec:
        return {"available": True, "reasons": [], "mode": None, "rule_id": None, "authorization": None}
    mode = str(spec.get("mode") or RESOURCE_ACCESS)
    actor_id = str(agent.get("id") or "")
    stewardships = world.get("stewardships") or {}
    stewarded_targets = {str(item) for item in (stewardships.get(actor_id) or set())}
    delegations = list(world.get("delegations") or [])

    if mode == RESOURCE_ACCESS:
        target = str(action_context.get("target") or spec.get("target") or "")
        scope = str(action_context.get("scope") or spec.get("scope") or "")
        if not target:
            return _deny(spec, "missing_delegation", attemptable=False, message="No configured resource target was supplied.")
        if target in stewarded_targets:
            return _allow(spec, {"type": "stewardship", "id": target})
        restrictions = list(world.get("restrictions") or [])
        restriction = next(
            (
                item for item in restrictions
                if str(item.get("actor") or "") == actor_id
                and str(item.get("target") or "") == target
                and (not scope or str(item.get("scope") or "") == scope)
                and str(item.get("status") or "active") == "active"
            ),
            None,
        )
        if restriction is not None:
            return _deny(
                spec,
                "access_restricted",
                attemptable=False,
                message="A steward restriction blocks delegated access until it is forgiven.",
                restriction=restriction,
            )
        matching = [
            item for item in delegations
            if str(item.get("source")) == actor_id
            and str(item.get("target")) == target
            and (not scope or str(item.get("scope")) == scope)
        ]
        active = [item for item in matching if str(item.get("status") or "active") == "active"]
        if active:
            chosen = sorted(active, key=lambda item: (int(item.get("granted_at", 0) or 0), str(item.get("delegation_id"))))[0]
            return _allow(spec, {"type": "delegation", "id": str(chosen.get("delegation_id"))})
        if any(str(item.get("status") or "") == "revoked" for item in matching):
            return _deny(spec, "delegation_revoked", message="The delegation for this resource was revoked.")
        return _deny(spec, "missing_delegation", message="This character has no stewardship or active delegation for the resource.")

    if mode == REQUEST_DECISION:
        candidates = action_context.get("request_choices") or []
        if len(candidates) > 1:
            return _deny(
                spec, "ambiguous_access_request", attemptable=False,
                message="Several requests are pending. Supply the request_id of the one you intend to decide.",
                available_requests=[str(item["request_id"]) for item in candidates],
            )
        request = action_context.get("request")
        if not request:
            return _deny(spec, "request_not_found", attemptable=False, message="No pending access request is available to decide.")
        decision = str(action_context.get("decision") or "approve")
        if str(request.get("requester") or "") == actor_id:
            return _deny(spec, "self_approval_forbidden", message="The requester cannot decide their own request.")
        if str(request.get("target") or "") not in stewarded_targets:
            return _deny(spec, "missing_stewardship", message="Only a steward of the request target can decide this request.")
        if str(request.get("status") or "pending") != "pending":
            return _deny(spec, "request_not_pending", message="This access request is already resolved.")
        if decision == "approve":
            proposed = dict(action_context.get("proposed") or {})
            if str(proposed.get("subject") or request.get("requester")) != str(request.get("requester")):
                return _deny(spec, "request_subject_mismatch", message="The approval subject does not match the request requester.")
            if str(proposed.get("target") or request.get("target")) != str(request.get("target")):
                return _deny(spec, "request_target_mismatch", message="The approval target does not match the request target.")
            if str(proposed.get("scope") or request.get("scope")) != str(request.get("scope")):
                return _deny(spec, "request_scope_mismatch", message="The approval scope does not match the request scope.")
            duplicate = next(
                (
                    item for item in delegations
                    if str(item.get("source")) == str(request.get("requester"))
                    and str(item.get("target")) == str(request.get("target"))
                    and str(item.get("scope")) == str(request.get("scope"))
                    and str(item.get("status") or "active") == "active"
                ),
                None,
            )
            if duplicate is not None:
                return _deny(spec, "duplicate_delegation", message="An active delegation already covers this request tuple.")
        return _allow(spec, request=request, proposed=dict(action_context.get("proposed") or {}))

    if mode == DELEGATION_REVOCATION:
        candidates = action_context.get("delegation_choices") or []
        if len(candidates) > 1:
            return _deny(
                spec, "ambiguous_delegation", attemptable=False,
                message="Several delegations are active. Supply the delegation_id of the one you intend to revoke.",
                available_delegations=[str(item["delegation_id"]) for item in candidates],
            )
        delegation = action_context.get("delegation")
        if not delegation:
            return _deny(spec, "delegation_not_found", attemptable=False, message="No active delegation is available to revoke.")
        if str(delegation.get("status") or "active") != "active":
            return _deny(spec, "delegation_not_active", message="This delegation is already inactive.")
        if str(delegation.get("target") or "") not in stewarded_targets:
            return _deny(spec, "missing_stewardship", message="Only a steward of the target can revoke this delegation.")
        return _allow(spec, delegation=delegation)

    if mode == VIOLATION_REVIEW:
        violation = action_context.get("violation")
        if not violation:
            return _deny(spec, "violation_not_found", attemptable=False, message="No violation is available to review.")
        status = str(violation.get("status") or "undetected")
        if status == "undetected":
            return _deny(spec, "violation_not_observed", message="An undetected violation is not available to the steward.")
        if status not in {"observed", "sanctioned"}:
            return _deny(spec, "violation_already_resolved", message="This violation is already resolved.")
        if str(violation.get("target") or "") not in stewarded_targets:
            return _deny(spec, "missing_stewardship", message="Only a steward of the target can review this violation.")
        return _allow(spec, violation=violation)

    return _deny(spec, "unsupported_authorization_mode", attemptable=False, message="The configured authorization mode is not supported.")
