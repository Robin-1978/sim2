from __future__ import annotations

from typing import Any, TYPE_CHECKING

from ..world.agent_policies import role_policy_text

if TYPE_CHECKING:
    from ..platform.runtime import Platform


def role_policy(platform: Platform, role: str, *, profile: str | None = None) -> str:
    prompt = platform.store.repositories.memory.get_prompt("agent", {}) or {}
    return role_policy_text(prompt, role, profile=profile)


def configured_evolution_trigger(platform: Platform, task_type: str) -> dict[str, Any] | None:
    """Return the declarative contract for one world trigger or cadence task."""

    root = platform.store.repositories.metadata.get("evolution", {}) or {}
    root = root.get("evolution", root) if isinstance(root, dict) else {}
    contracts = root.get("contracts") if isinstance(root, dict) else None
    if isinstance(contracts, dict) and isinstance(contracts.get(str(task_type)), dict):
        return {"id": str(task_type), "contract": True, "agent_contract": dict(contracts[str(task_type)])}
    prefix = "trigger:"
    if not str(task_type).startswith(prefix):
        return None
    trigger_id = str(task_type)[len(prefix):]
    root = platform.store.repositories.metadata.get("evolution", {}) or {}
    root = root.get("evolution", root) if isinstance(root, dict) else {}
    for trigger in (root.get("triggers", []) or []) if isinstance(root, dict) else []:
        if isinstance(trigger, dict) and str(trigger.get("id") or "") == trigger_id:
            return dict(trigger)
    return None


def configured_evolution_group(platform: Platform, task_type: str) -> dict[str, Any] | None:
    """Return the declarative contract for one configured evidence group."""

    prefix = "event_group:"
    if not str(task_type).startswith(prefix):
        return None
    group_id = str(task_type)[len(prefix):]
    root = platform.store.repositories.metadata.get("evolution", {}) or {}
    root = root.get("evolution", root) if isinstance(root, dict) else {}
    consumers = ((root.get("event_wake_policy", {}) or {}).get("consumers", {}) or {}) if isinstance(root, dict) else {}
    for policy in consumers.values() if isinstance(consumers, dict) else []:
        if not isinstance(policy, dict):
            continue
        for group in policy.get("event_groups", []) or []:
            if isinstance(group, dict) and str(group.get("id") or "") == group_id:
                contract = group.get("agent_contract")
                return dict(contract) if isinstance(contract, dict) else None
    return None

def interaction_tools(task_type: str) -> tuple[str, ...] | None:
    """Only allow a reply to the kind of interaction that woke the character."""

    if not task_type.startswith("instant:"):
        return None
    if task_type.removeprefix("instant:") in {"trade.offer_created", "trade.countered"}:
        return ("accept_trade_offer", "counter_trade_offer", "reject_trade_offer", "wait")
    return ("send_message", "wait")


def is_triggered_task(task_type: str, context: dict[str, Any]) -> bool:
    return task_type.startswith(("trigger:", "event:")) or bool((context.get("evolution_trigger") or {}).get("triggered"))
