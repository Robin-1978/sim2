"""Per-world model request quotas, including gateway retries."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from ...world.time import world_time_view


class ModelRequestBudgetExhausted(RuntimeError):
    pass


_request: ContextVar[tuple[Any, str, bool, bool] | None] = ContextVar("model_request_budget", default=None)


def _quota(store: Any, role: str, task: str) -> tuple[dict, str, bool]:
    rules = store.repositories.metadata.get("rules", {}) or {}
    policy = rules.get("model_request_budget") or {}
    if task.startswith("instant:player_"):
        return policy, "interaction", False
    group = "resident" if role in {"agent_decision", "agent_reflection"} else role
    emergency = any(task == name for name in policy.get("emergency_tasks", []))
    return policy, group, emergency


def _bucket(policy: dict, group: str, emergency: bool, counts: dict) -> str | None:
    cap = policy.get("limits", {}).get(group)
    if cap is None or counts.get(group, 0) < cap:
        return group
    if emergency and counts.get("emergency", 0) < policy.get("emergency", 0):
        return "emergency"
    return None


def _day_counts(store: Any) -> tuple[int, dict]:
    day = world_time_view(store)["day"]
    record = store.repositories.metadata.get("model_request_usage", {}) or {}
    return day, record.get("counts", {}) if record.get("day") == day else {}


def model_request_available(store: Any, role: str, task: str) -> bool:
    policy, group, emergency = _quota(store, role, task)
    return not policy or _bucket(policy, group, emergency, _day_counts(store)[1]) is not None


def model_requests_remaining(store: Any, role: str, task: str) -> int | None:
    policy, group, emergency = _quota(store, role, task)
    cap = policy.get("limits", {}).get(group)
    if cap is None:
        return None
    counts = _day_counts(store)[1]
    ordinary = max(0, cap - counts.get(group, 0))
    return ordinary + (max(0, policy.get("emergency", 0) - counts.get("emergency", 0)) if emergency else 0)


def model_request_usage(store: Any) -> dict[str, int | None]:
    policy = (store.repositories.metadata.rules().get("model_request_budget") or {})
    if not policy:
        return {}
    limits = policy["limits"]
    day, counts = _day_counts(store)
    interaction = counts.get("interaction", 0)
    automatic_roles = {"resident", "story", "director", "god"}
    automatic_limit = (sum(limits[role] for role in automatic_roles) + policy.get("emergency", 0)
                       if automatic_roles <= limits.keys() else None)
    return {"day": day, "automatic": sum(counts.values()) - interaction, "automatic_limit": automatic_limit,
            "interaction": interaction, "interaction_limit": limits.get("interaction")}


def _charge(store: Any, group: str, emergency: bool) -> None:
    with store.transaction():
        metadata = store.repositories.metadata
        policy = metadata.get("rules")["model_request_budget"]
        day, counts = _day_counts(store)
        bucket = _bucket(policy, group, emergency, counts)
        if bucket is None:
            raise ModelRequestBudgetExhausted(f"The daily {group} model request quota is exhausted.")
        counts[bucket] = counts.get(bucket, 0) + 1
        metadata.set("model_request_usage", {"day": day, "counts": counts})


@contextmanager
def model_request(store: Any, role: str, task: str) -> Iterator[None]:
    policy, group, emergency = _quota(store, role, task)
    if not policy:
        yield
        return
    _charge(store, group, emergency)
    token = _request.set((store, group, emergency, False))
    try:
        yield
    finally:
        _request.reset(token)


def charge_gateway_attempt() -> None:
    if (scope := _request.get()) is None:
        return
    store, group, emergency, first_attempt_seen = scope
    if first_attempt_seen:
        _charge(store, group, emergency)
    else:
        _request.set((store, group, emergency, True))
