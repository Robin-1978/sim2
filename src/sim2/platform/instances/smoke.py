"""Exercise the opening of a draft world in a disposable instance."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
import tempfile
from typing import Any

from ...world.intents.models import BehaviorIntent
from ..runtime import Platform
from .service import create_instance, validate_world_template, write_world_package_from_template


@dataclass(frozen=True)
class WorldTemplateSmoke:
    errors: list[str]
    opening: dict[str, Any] | None = None


def smoke_test_world_template(template: dict[str, Any], *, opening_check: dict[str, str] | None = None) -> list[str]:
    """Execute one initial behavior per Agent in a disposable SQLite world."""

    return inspect_world_template_opening(template, opening_check=opening_check).errors


def inspect_world_template_opening(
    template: dict[str, Any], *, opening_check: dict[str, str] | None = None,
    probe: Callable[[Platform, Path], dict[str, Any]] | None = None,
) -> WorldTemplateSmoke:
    """Allow an authoring check to fork the same initial instance used for the smoke test."""

    structural = validate_world_template(template)
    if not structural["valid"]:
        return WorldTemplateSmoke(list(structural["errors"]))
    if opening_check is not None:
        key = opening_check.get("property")
        properties = template["world"]["properties"]
        if not isinstance(key, str) or type(properties.get(key)) not in (int, float):
            return WorldTemplateSmoke([f"Set template.world.properties.{key} directly to its numeric initial value, for example 0."])
        if opening_check.get("direction") not in ("increase", "decrease"):
            return WorldTemplateSmoke(["opening_check direction must be increase or decrease"])
    errors: list[str] = []
    opening = None
    try:
        with tempfile.TemporaryDirectory(prefix="sim2-world-smoke-") as directory:
            root = Path(directory)
            package = write_world_package_from_template(template, root / "package", validate_template=False)
            db_path = create_instance(package, "smoke", root / "runtime")
            platform = Platform(db_path)
            try:
                if probe is not None:
                    opening = probe(platform, root)
                initial = platform.store.repositories.metadata.world_properties()
                for agent in platform.store.repositories.entities.list_agents():
                    actor_id = str(agent["id"])
                    view = platform.view.build_decision_view(actor_id, include_diagnostics=True)
                    candidates = [
                        item for item in (view.get("executable_behaviors") or [])
                        if not item.get("target_required") and not item.get("requires_target")
                    ]
                    if not candidates:
                        diagnostics = view.get("unavailable_behavior_diagnostics") or []
                        detail = "; ".join(
                            f"{item.get('behavior_id')}: {', '.join(str(value) for value in (item.get('failed') or []))}"
                            for item in diagnostics[:8]
                        )
                        errors.append(
                            f"runtime smoke: agent {actor_id} has no executable initial behavior"
                            + (f"; {detail}" if detail else "")
                        )
                        continue
                    choice = candidates[0]
                    behavior_ref = str(choice.get("behavior_ref") or choice.get("ref") or "")
                    if not behavior_ref:
                        errors.append(f"runtime smoke: agent {actor_id} executable behavior has no Platform reference")
                        continue
                    started = platform.submit_behavior(BehaviorIntent(
                        actor_id=actor_id,
                        behavior_ref=behavior_ref,
                        target={},
                        parameters=dict(choice.get("parameters") or {}),
                        reason="WorldBuilder runtime smoke validation.",
                        confidence=1.0,
                        intent_id=f"world-builder-smoke:{actor_id}",
                    ))
                    if started.get("status") != "accepted":
                        errors.append(f"runtime smoke: agent {actor_id} could not start {choice.get('name') or behavior_ref}: {started.get('message') or started.get('failed_check')}")
                        continue
                    for _ in range(max(1, int(started.get("remaining_minutes", 1) or 1))):
                        platform.step()
                    outcome, _ = platform.behavior_outcome_evidence(actor_id, started["execution_id"])
                    if not outcome or outcome.get("event_type") != "behavior.completed":
                        result = outcome.get("result") if outcome else "no outcome was recorded"
                        started_actions = platform.store.repositories.events.recent_events_by_types(
                            ["action.started"], actor_id=actor_id, limit=1,
                            payload_fields={"execution_id": started["execution_id"]},
                        )
                        detail = ""
                        if started_actions:
                            action_id = started_actions[0].get("action_id")
                            action = next((item for item in template["actions"] if item["id"] == action_id), {})
                            detail = f"; last action={action_id}, failure condition={action.get('failure', {}).get('condition')}"
                        errors.append(f"runtime smoke: agent {actor_id} behavior did not complete: {result}{detail}")
                if opening_check is not None:
                    key = opening_check["property"]
                    direction = opening_check["direction"]
                    before = initial[key]
                    after = platform.store.repositories.metadata.world_properties().get(key)
                    if type(after) not in (int, float) or (after - before) * (1 if direction == "increase" else -1) <= 0:
                        errors.append(f"opening routine must {direction} {key}; observed {before} -> {after}")
            finally:
                platform.close()
    except Exception as exc:
        errors.append(f"runtime smoke could not build or execute the template: {exc}")
    return WorldTemplateSmoke(errors, opening)
