"""Protect pending commitments when their declared settlement terms change."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from ...world.action_variants import bind_action_kind


class UpgradeGuard(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: str = Field(min_length=1)
    action_kinds: dict[str, str] = Field(min_length=1)
    resources: list[str] = Field(min_length=1)
    offers: list[str] = Field(min_length=1)


_GUARDS = TypeAdapter(list[UpgradeGuard])


def parse_upgrade_guards(value: Any) -> list[UpgradeGuard]:
    guards = _GUARDS.validate_python(value)
    if len({guard.id for guard in guards}) != len(guards):
        raise ValueError("duplicate instance upgrade guard ID")
    return guards


def _terms(action: dict | None, kind: str) -> dict | None:
    if not action or kind not in (action.get("variants") or {}):
        return None
    bound = bind_action_kind(action, {"kind": kind})
    return {key: value for key, value in bound.items()
            if key not in {"status", "created_revision", "definition_version", "version"}}


def check_upgrade_guards(store: Any, next_actions: list[dict], next_behaviors: list[dict]) -> set[str]:
    repo = store.repositories
    guards = parse_upgrade_guards(repo.metadata.setting().get("instance_upgrade_guards", []))
    if not guards:
        return set()
    balance = repo.entities.resource_amounts()
    pending = repo.activity.active_action_kinds({action for guard in guards for action in guard.action_kinds})
    scheduled = set().union(*pending.values())
    unsettled = [
        guard for guard in guards if scheduled.intersection(guard.action_kinds.items())
        or any(balance.get(resource, 0) > 0 for resource in guard.resources)
    ]
    proposed_offers = {row["id"]: row for row in next_behaviors if "bt" in row}
    retired = {ref for guard in guards for ref in guard.offers if ref not in proposed_offers}
    if not unsettled:
        return retired
    current = {row["id"]: row for row in repo.entities.get_definitions("action_def")}
    proposed = {row["id"]: row for row in next_actions}
    current_offers = {row["id"]: row for row in repo.entities.get_definitions("offer_def")}
    for guard in unsettled:
        changed_action = any(_terms(current.get(action), kind) != _terms(proposed.get(action), kind)
                             for action, kind in guard.action_kinds.items())
        changed_offer = any(
            [current_offers.get(ref, {}).get(key) for key in ("bt", "args", "entry_conditions")] !=
            [proposed_offers.get(ref, {}).get(key) for key in ("bt", "args", "entry_conditions")]
            for ref in guard.offers
        )
        if changed_action or changed_offer:
            raise ValueError(f"Cannot upgrade {guard.id}: settle its pending commitments under the current terms first.")
    return retired
