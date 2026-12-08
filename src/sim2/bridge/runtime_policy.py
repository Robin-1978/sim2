from __future__ import annotations

from typing import Any, TYPE_CHECKING

from ..world.agent_policies import role_policy_text

if TYPE_CHECKING:
    from ..platform.runtime import Platform


def role_policy(platform: Platform, role: str, *, profile: str | None = None) -> str:
    return role_policy_text(platform.view.agent_prompt(), role, profile=profile)


def interaction_tools(task_type: str) -> tuple[str, ...] | None:
    """Only allow a reply to the kind of interaction that woke the character."""

    if not task_type.startswith("instant:"):
        return None
    if task_type.removeprefix("instant:") in {"trade.offer_created", "trade.countered"}:
        return ("accept_trade_offer", "counter_trade_offer", "reject_trade_offer", "wait")
    return ("send_message", "wait")


def is_triggered_task(task_type: str, context: dict[str, Any]) -> bool:
    return task_type.startswith(("trigger:", "event:")) or bool((context.get("evolution_trigger") or {}).get("triggered"))
