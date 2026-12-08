"""Commit structural proposals and their progress as one world operation."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from .growth import growth_count
from .service import PlatformService


@dataclass(frozen=True)
class StructuralTask:
    actor_id: str
    task_type: str
    contract: dict[str, Any]
    plan: dict[str, Any]
    task_id: str | None = None
    claim_token: str = ""
    occurrence: str = ""

    @property
    def stages(self) -> list[dict[str, Any]]:
        return self.contract.get("stages") or []

    @property
    def proposal_limit(self) -> int:
        return int(self.contract.get("max_proposals") or 0)

    @property
    def progress_key(self) -> str:
        plan_id = self.plan.get("plan_id")
        prefix = f"{self.actor_id}:{self.task_type}"
        if self.task_id and (not plan_id or self.task_id != f"world-plan:growth:{plan_id}"):
            key = f"{prefix}:task:{self.task_id}"
            return f"{key}:{self.occurrence}" if self.occurrence else key
        if self.stages or self.task_id:
            return f"{prefix}:{plan_id or self.plan.get('target_cell') or 'no-plan'}"
        return ""


@dataclass(frozen=True)
class StructuralProgress:
    stage_index: int = 0
    accepted: list[str] = field(default_factory=list)
    applied_count: int = 0
    receipt: dict[str, Any] | None = None
    missing: list[str] = field(default_factory=list)
    stage_missing: list[str] = field(default_factory=list)


if TYPE_CHECKING:
    from .evolution_service import EvolutionService
    from .targets import TargetResolver


@dataclass(eq=False, repr=False)
class StructuralTaskService(PlatformService):
    def structural_progress(self, task: StructuralTask) -> StructuralProgress:
        with self.store.read_transaction():
            return self._load_progress(task)

    evolution: EvolutionService
    targets: TargetResolver

    def _load_progress(self, task: StructuralTask) -> StructuralProgress:
        entry = (self.store.repositories.metadata.get("structural_progress", {}) or {}).get(task.progress_key) or {}
        index = min(len(task.stages), max(0, int(entry.get("stage_index", 0) or 0)))
        while index < len(task.stages):
            required = task.stages[index].get("required_content")
            if not required or self.missing_content(task, required):
                break
            index += 1
        missing = self.missing_content(task) if index == len(task.stages) else []
        receipt = None
        if index == len(task.stages) and not missing and (task.stages or entry.get("status") == "completed"):
            receipt = entry.get("receipt") or {"status": "accepted", "task_status": "completed"}
        return StructuralProgress(index, list(entry.get("accepted") or []), int(entry.get("applied_count") or 0),
                                  receipt=receipt, missing=missing)

    def commit_structural_intent(
        self, task: StructuralTask, progress: StructuralProgress, submit: Callable[[], dict[str, Any]],
    ) -> tuple[dict[str, Any], StructuralProgress]:
        updated = progress

        def commit() -> dict[str, Any]:
            nonlocal updated
            current = self._load_progress(task) if task.progress_key else progress
            if current.receipt:
                updated = current
                return current.receipt
            result = submit()
            status = result.get("status")
            if status not in {"accepted", "wait"}:
                return result
            accepted = status == "accepted"
            index = current.stage_index
            stage_missing = []
            if index < len(task.stages):
                required = task.stages[index].get("required_content") or {}
                stage_missing = self.missing_content(task, required)
                if not required and not accepted:
                    stage_missing = ["one accepted proposal for this stage"]
                if not stage_missing:
                    index += 1
            labels = current.accepted
            if accepted:
                label = next((result[key] for key in ("name", "choice", "definition_type", "kind", "summary")
                              if result.get(key)), "accepted proposal")
                labels = [*labels[-29:], str(label)[:120]]
            applied = current.applied_count + int(accepted)
            missing = self.missing_content(task) if index == len(task.stages) else []
            complete = index == len(task.stages) and not missing and (
                bool(task.stages or task.contract.get("required_content"))
                or status == "wait"
                or (task.proposal_limit and applied >= task.proposal_limit)
            )
            if complete:
                result = {**result, "task_status": "completed"}
            updated = replace(current, stage_index=index, accepted=labels, applied_count=applied,
                              receipt=result if complete else None, missing=missing, stage_missing=stage_missing)
            self._save_progress(task, updated)
            return result

        if task.task_id:
            result = self.evolution.commit_evolution_intent(task.task_id, task.claim_token, commit)
        else:
            with self.store.transaction():
                result = commit()
        return result, updated

    def _save_progress(self, task: StructuralTask, progress: StructuralProgress) -> None:
        if not task.progress_key:
            return
        metadata = self.store.repositories.metadata
        ledger = dict(metadata.get("structural_progress", {}) or {})
        ledger[task.progress_key] = {
            "stage_index": progress.stage_index,
            "updated_minute": metadata.world_minute(),
            "status": "completed" if progress.receipt else "in_progress",
            "accepted": progress.accepted,
            "applied_count": progress.applied_count,
            **({"receipt": progress.receipt} if progress.receipt else {}),
        }
        metadata.set("structural_progress", ledger)

    def missing_content(self, task: StructuralTask, required: dict[str, Any] | None = None) -> list[str]:
        """Return contract-required content that does not exist yet.

        Exact ids are supported, but the preferred contract uses semantic
        requirements: an effect family, an authorization operation, or an
        authorization rule mode.  Content may then choose its own visible
        names without failing the structural gate.
        """

        if required is None:
            required = task.contract.get("required_content")
        if not isinstance(required, dict):
            return []
        entities = self.store.repositories.entities
        missing: list[str] = []
        if required.get("growth_cell"):
            plan = task.plan
            raw_cell = required.get("growth_cell")
            cell = str((plan.get("target_cell") if raw_cell is True else raw_cell) or "").strip()
            if cell:
                count = growth_count(self.store, cell, behavior_action=plan.get("behavior_action"))
                baseline = int(plan.get("baseline", 0) or 0)
                if count <= baseline:
                    missing.append(f"growth: {cell} count must exceed {baseline}")
        for raw in required.get("entities") or []:
            name = str(raw)
            canonical = self.targets.canonical_id(name)
            found = False
            if canonical:
                try:
                    entities.get_entity(str(canonical))
                    found = True
                except KeyError:
                    found = False
            if not found:
                missing.append(f"entity: {name}")
        behavior_values: set[str] = set()
        behaviors = list(entities.get_definitions("bt_def"))
        for item in behaviors:
            behavior_values.update({
                str(item.get("id") or "").casefold(),
                str(item.get("agent_label") or "").casefold(),
                str(item.get("name") or "").casefold(),
            })
        for raw in required.get("behaviors") or []:
            if str(raw).casefold() not in behavior_values:
                missing.append(f"behavior: {raw}")
        for raw in required.get("behaviors_using_action") or []:
            wanted = str(raw).casefold()
            if not any(
                str(node.get("action_id") or "").casefold() == wanted
                for item in behaviors
                for node in (item.get("nodes") or [])
                if isinstance(node, dict)
            ):
                missing.append(f"behavior using action: {raw}")
        action_defs = list(entities.get_definitions("action_def"))
        effect_types: set[str] = set()
        for action in action_defs:
            for effect in action.get("effects") or []:
                if isinstance(effect, dict):
                    effect_types.add(str(effect.get("type") or effect.get("op") or "").casefold())
        for raw in required.get("behavior_effects") or []:
            if str(raw).casefold() not in effect_types:
                missing.append(f"effect: {raw}")
        source_id = 0
        if required.get("definition_types_since_source"):
            source_task = self.store.repositories.evolution.get_task(task.task_id or "") or {}
            source_id = int(source_task.get("source_event_id") or max(
                (int(row.get("event_id") or 0) for row in source_task.get("source_events") or [] if isinstance(row, dict)),
                default=0,
            ))
            rows = self.store.connection.execute(
                "SELECT data_json FROM event_log WHERE event_type='definition.registered' AND event_id>?",
                (source_id,),
            ).fetchall()
            registered_types = set()
            for row in rows:
                try:
                    payload = json.loads(row["data_json"] or "{}")
                except (TypeError, json.JSONDecodeError):
                    continue
                if isinstance(payload, dict) and isinstance(payload.get("definition_type"), str):
                    registered_types.add(payload["definition_type"].casefold())
            for raw in required.get("definition_types_since_source") or []:
                if str(raw).casefold() not in registered_types:
                    missing.append(f"definition since source: {raw}")
        for raw in required.get("generic_parameters") or []:
            parameter = str(raw)
            found = False
            for action in action_defs:
                if parameter not in (action.get("parameters") or {}):
                    continue
                if any(
                    isinstance(effect, dict)
                    and any(str(value) == f"context.{parameter}" for value in effect.values())
                    for field in ("effects", "progress_effects")
                    for effect in (action.get(field) or [])
                ):
                    found = True
                    break
            if not found:
                missing.append(f"generic parameter: {parameter}")
        operations: set[tuple[str, str]] = set()
        for behavior in behaviors:
            operation = str(behavior.get("authorization_operation") or "").casefold()
            decision = str(behavior.get("authorization_decision") or "").casefold()
            operations.add((operation, decision))
            operations.add((operation, ""))
        for raw in required.get("behavior_operations") or []:
            value = str(raw)
            if ":" in value:
                operation, decision = value.split(":", 1)
                found = (operation.casefold(), decision.casefold()) in operations
            else:
                found = (value.casefold(), "") in operations
            if not found:
                missing.append(f"operation: {value}")
        relationships = list(entities.list_relationships())
        for raw in required.get("relationships") or []:
            if not isinstance(raw, dict):
                continue
            source = str(self.targets.canonical_id(str(raw.get("from") or "")) or raw.get("from") or "")
            target = str(self.targets.canonical_id(str(raw.get("to") or "")) or raw.get("to") or "")
            kind = str(raw.get("type") or "")
            found = any(
                str(item.get("from") or "") == source
                and str(item.get("to") or "") == target
                and str(item.get("type") or "") == kind
                for item in relationships
            )
            if not found:
                missing.append(f"relationship: {raw.get('from')} -> {raw.get('to')} ({kind})")
        rules = (self.store.repositories.metadata.get("rules", {}) or {}).get("world_rules", []) or []
        rule_values: set[str] = set()
        authorization_modes: set[str] = set()
        for item in rules:
            rule_values.update({str(item.get("id") or "").casefold(), str(item.get("name") or "").casefold()})
            effect = item.get("effect") if isinstance(item.get("effect"), dict) else {}
            if str(effect.get("type") or "") == "authorization":
                authorization_modes.add(str(effect.get("mode") or "resource_access").casefold())
        for raw in required.get("rules") or []:
            if str(raw).casefold() not in rule_values:
                missing.append(f"rule: {raw}")
        for raw in required.get("authorization_modes") or []:
            if str(raw).casefold() not in authorization_modes:
                missing.append(f"authorization mode: {raw}")
        return missing
