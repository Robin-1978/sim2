from __future__ import annotations

from typing import Any


def normalize_provider_intent(role: str, data: dict[str, Any]) -> dict[str, Any]:
    """Normalize harmless provider wrappers without changing intent meaning."""

    normalized = dict(data)
    if normalized.get("status") == "wait" and normalized.keys() <= {"status", "reason"}:
        normalized["intent_type"] = normalized.pop("status")
    if role != "agent_decision":
        return normalized
    nested = normalized.get("parameters")
    nested_choice = nested.get("choice") if isinstance(nested, dict) else None
    choice_detail = normalized.get("choice_detail") if isinstance(normalized.get("choice_detail"), dict) else {}
    choice = normalized.get("choice")
    intent_names = {"request_behavior", "select_behavior"}
    if isinstance(choice, str) and choice.casefold() in intent_names:
        candidate = (
            nested_choice
            or choice_detail.get("behavior_name")
            or choice_detail.get("choice")
            or normalized.get("behavior")
            or normalized.get("behavior_name")
        )
        if isinstance(candidate, str) and candidate.strip():
            normalized["choice"] = candidate
            if isinstance(nested, dict):
                for key in ("target", "reason", "confidence"):
                    if normalized.get(key) in (None, "") and nested.get(key) not in (None, ""):
                        normalized[key] = nested.get(key)
                normalized["parameters"] = {
                    key: value for key, value in nested.items()
                    if key not in {"choice", "target", "reason", "confidence"}
                }
    elif not isinstance(choice, str) or not choice.strip():
        candidate = normalized.get("behavior") or normalized.get("behavior_name")
        if isinstance(candidate, str) and candidate.strip():
            normalized["choice"] = candidate
    target = normalized.get("target")
    if isinstance(target, str) and target.strip():
        normalized["target"] = {"name": target.strip()}
    elif isinstance(target, dict):
        target_copy = dict(target)
        if not target_copy.get("name"):
            for key, value in target_copy.items():
                if str(key).casefold() in {"participant", "entity", "target"} and isinstance(value, str) and value.strip():
                    target_copy["name"] = value.strip()
                    break
        normalized["target"] = target_copy
    return normalized
