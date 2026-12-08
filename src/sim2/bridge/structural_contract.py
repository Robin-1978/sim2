"""Structural God contracts, semantic postconditions, and durable stage progress."""

from __future__ import annotations

import json
from typing import Any, Callable, TYPE_CHECKING

from ..world.growth import growth_count
from ..agents.session import AgentTurn
from .session import ReactSession

if TYPE_CHECKING:
    from ..platform.runtime import Platform


class StructuralContract:
    def __init__(self, platform: Platform):
        self.platform = platform

    @staticmethod
    def applies(session: ReactSession) -> bool:
        return session.completion == "structural"

    def unfinished(self, session: ReactSession, result: dict[str, Any]) -> dict[str, Any]:
        if not self.applies(session):
            return result
        return {**result, "task_status": "incomplete", "accepted_proposals": session.accepted_proposals}

    def resume_completed(self, session: ReactSession) -> bool:
        stages = self.stages(session)
        if stages and session.stage_index >= len(stages):
            if correction := self._contract_correction(session):
                self._apply_contract_correction(session, correction)
                self._save_structural_progress(session, status="in_progress")
                return False
            self._save_structural_progress(session, status="completed")
            return True
        return False

    def _structural_progress_key(self, session: ReactSession) -> str:
        """Identify one structural plan across retries of the same God task."""

        if not self.applies(session):
            return ""
        plan = session.context.get("season_plan") if isinstance(session.context.get("season_plan"), dict) else {}
        plan_id = plan.get("plan_id")
        if session.evolution_task_id:
            if not plan_id or session.evolution_task_id != f"world-plan:growth:{plan_id}":
                return f"{session.actor_id}:{session.task_type}:task:{session.evolution_task_id}"
        scope = str(plan_id or plan.get("target_cell") or "no-plan")
        return f"{session.actor_id}:{session.task_type}:{scope}"

    def restore(self, session: ReactSession) -> None:
        """Resume the persisted stage boundary after an interrupted session.

        Stage instructions tell the model what to propose next; accepted facts
        remain in SQLite and are re-checked semantically.  Persisting only the
        stage index and a short accepted summary therefore keeps the prompt
        bounded while avoiding a full replay of old proposals.
        """

        key = self._structural_progress_key(session)
        stages = self.stages(session)
        if not key or not stages:
            return
        progress = (self.platform.store.repositories.metadata.get("structural_progress", {}) or {}).get(key)
        progress = progress if isinstance(progress, dict) else {}
        stage_index = min(len(stages), max(0, int(progress.get("stage_index", 0) or 0)))
        session.stage_index = stage_index
        # The proposal may have committed before the checkpoint was saved.
        # Only skip a stage whose semantic postcondition is already true.
        while session.stage_index < len(stages):
            stage = stages[session.stage_index]
            required = stage.get("required_content") if isinstance(stage, dict) else None
            if not required or self._required_content_missing(session, required):
                break
            session.stage_index += 1
        accepted = [str(item) for item in (progress.get("accepted") or []) if str(item)]
        if accepted:
            session.messages.append({
                "role": "user",
                "content": "Structural progress already accepted: " + ", ".join(accepted[-12:]) + ". Continue from the current stage.",
            })

    def _save_structural_progress(self, session: ReactSession, result: dict[str, Any] | None = None, *, status: str = "") -> None:
        """Persist the stage boundary and a bounded accepted-proposal summary."""

        key = self._structural_progress_key(session)
        if not key:
            return
        with self.platform.store.transaction():
            progress = dict(self.platform.store.repositories.metadata.get("structural_progress", {}) or {})
            entry = dict(progress.get(key) or {})
            entry["stage_index"] = int(session.stage_index)
            entry["updated_minute"] = int(self.platform.store.repositories.metadata.get("world_minute", 0) or 0)
            if status:
                entry["status"] = status
            else:
                entry.setdefault("status", "in_progress")
            if isinstance(result, dict) and str(result.get("status")) == "accepted":
                label = (
                    result.get("name")
                    or result.get("choice")
                    or result.get("definition_type")
                    or result.get("kind")
                    or result.get("summary")
                    or "accepted proposal"
                )
                accepted = [str(item) for item in (entry.get("accepted") or [])]
                accepted.append(str(label)[:120])
                entry["accepted"] = accepted[-30:]
            progress[key] = entry
            self.platform.store.repositories.metadata.set("structural_progress", progress)

    def _required_content_missing(self, session: ReactSession, required: dict[str, Any] | None = None) -> list[str]:
        """Return contract-required content that does not exist yet.

        Exact ids are supported, but the preferred contract uses semantic
        requirements: an effect family, an authorization operation, or an
        authorization rule mode.  Content may then choose its own visible
        names without failing the structural gate.
        """

        if required is None:
            contract = session.context.get("evolution_trigger")
            required = contract.get("required_content") if isinstance(contract, dict) else None
        if not isinstance(required, dict):
            return []
        entities = self.platform.store.repositories.entities
        missing: list[str] = []
        if required.get("growth_cell"):
            plan = session.context.get("season_plan") if isinstance(session.context.get("season_plan"), dict) else {}
            raw_cell = required.get("growth_cell")
            cell = str((plan.get("target_cell") if raw_cell is True else raw_cell) or "").strip()
            if cell:
                count = growth_count(self.platform.store, cell, behavior_action=plan.get("behavior_action"))
                baseline = int(plan.get("baseline", 0) or 0)
                if count <= baseline:
                    missing.append(f"growth: {cell} count must exceed {baseline}")
        for raw in required.get("entities") or []:
            name = str(raw)
            canonical = self.platform.targets.canonical_id(name)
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
            task = self.platform.store.repositories.evolution.get_task(session.evolution_task_id or "") or {}
            source_id = int(task.get("source_event_id") or max(
                (int(row.get("event_id") or 0) for row in task.get("source_events") or [] if isinstance(row, dict)),
                default=0,
            ))
            rows = self.platform.store.connection.execute(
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
            source = str(self.platform.targets.canonical_id(str(raw.get("from") or "")) or raw.get("from") or "")
            target = str(self.platform.targets.canonical_id(str(raw.get("to") or "")) or raw.get("to") or "")
            kind = str(raw.get("type") or "")
            found = any(
                str(item.get("from") or "") == source
                and str(item.get("to") or "") == target
                and str(item.get("type") or "") == kind
                for item in relationships
            )
            if not found:
                missing.append(f"relationship: {raw.get('from')} -> {raw.get('to')} ({kind})")
        rules = (self.platform.store.repositories.metadata.get("rules", {}) or {}).get("world_rules", []) or []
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

    def _contract_correction(self, session: ReactSession) -> dict[str, Any] | None:
        if not self.applies(session):
            return None
        missing = self._required_content_missing(session)
        if not missing:
            return None
        return {
            "status": "incomplete",
            "failed_check": "required_content",
            "missing": missing,
            "message": (
                "The structural contract is incomplete. Missing: "
                + ", ".join(missing)
                + ". Submit the missing proposals now; do not wait until every required item exists."
            ),
        }

    def _apply_contract_correction(self, session: ReactSession, correction: dict[str, Any]) -> None:
        session.last_result = correction
        session.context["last_platform_result"] = correction
        session.context["contract_missing"] = list(correction.get("missing") or [])
        session.messages.append({"role": "user", "content": str(correction["message"])})

    def _structural_required(self, session: ReactSession) -> bool:
        contract = session.context.get("evolution_trigger")
        return bool(isinstance(contract, dict) and isinstance(contract.get("required_content"), dict) and contract.get("required_content"))

    def stages(self, session: ReactSession) -> list[dict[str, Any]] | None:
        contract = session.context.get("evolution_trigger")
        stages = contract.get("stages") if isinstance(contract, dict) else None
        return stages if self.applies(session) and isinstance(stages, list) and stages else None

    def _advance_structural_stage(self, session: ReactSession, *, submitted: bool) -> str:
        """Check the current atomic stage, advance when complete, and tell the caller whether to finish."""

        stages = self.stages(session)
        if not stages:
            return "none"
        if session.stage_index >= len(stages):
            return "finish"
        stage = stages[session.stage_index] if isinstance(stages[session.stage_index], dict) else {}
        required = stage.get("required_content") if isinstance(stage.get("required_content"), dict) else {}
        missing = self._required_content_missing(session, required)
        if not required and not submitted:
            missing = ["one accepted proposal for this stage"]
        if missing:
            self._apply_contract_correction(session, {
                "status": "incomplete",
                "failed_check": "required_content",
                "missing": missing,
                "message": (
                    f"Structural stage {session.stage_index + 1}/{len(stages)}: "
                    + str(stage.get("instruction") or "")
                    + " Missing: " + ", ".join(missing)
                    + ". Submit the next proposal for this stage."
                ),
            })
            return "continue"
        session.stage_index += 1
        if session.stage_index >= len(stages):
            return "finish"
        return "continue"

    @staticmethod
    def proposal_limit(session: ReactSession) -> int:
        contract = session.context.get("evolution_trigger") or {}
        return int(contract.get("max_proposals") or 0)

    @staticmethod
    def proposal_budget_rejection() -> dict[str, Any]:
        return {"status": "rejected", "task_status": "incomplete", "failed_check": "proposal_budget", "retryable": True, "message": "The accepted proposal limit for this task has been reached."}

    @staticmethod
    def history_arguments(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Summarize a submitted proposal instead of resending its full definition.

        The accepted content already lives in SQLite and the immediate tool
        message carries the exact platform result.  Re-rendering every earlier
        Action tree on each later stage is the largest avoidable source of
        structural prompt growth.
        """

        if tool_name not in {
            "propose_entity", "propose_definition", "propose_world_change",
            "propose_institution", "approve_institution", "revise_institution",
        }:
            return arguments
        summary: dict[str, Any] = {}
        for key in ("entity_type", "name", "definition_type", "change_type", "summary", "property", "reason"):
            value = arguments.get(key)
            if value not in (None, "", [], {}):
                summary[key] = value if not isinstance(value, str) else value[:160]
        for key in ("definition", "followup_behavior", "followup_recipe", "rule", "route", "relationship", "faction", "event"):
            value = arguments.get(key)
            if not isinstance(value, dict):
                continue
            label = value.get("name") or value.get("id") or value.get("label") or value.get("summary")
            summary[key] = {"name": str(label)[:160]} if label else {"submitted": True}
        return summary or {"submitted": tool_name}

    @staticmethod
    def history_result(tool_name: str, result: dict[str, Any]) -> dict[str, Any]:
        """Keep structural read history small; the full result is in the tool message."""

        if tool_name == "query_world_index":
            items = result.get("items") if isinstance(result.get("items"), list) else []
            return {
                "status": result.get("status"),
                "cell": result.get("cell"),
                "total": result.get("total"),
                "names": [str(item.get("name") or "") for item in items[:6] if isinstance(item, dict)],
                "next_offset": result.get("next_offset"),
            }
        if tool_name == "inspect_definition":
            definition = result.get("definition") if isinstance(result.get("definition"), dict) else {}
            return {
                "status": result.get("status"),
                "found": result.get("found"),
                "kind": definition.get("kind"),
                "name": definition.get("name") or result.get("name"),
            }
        return result

    def commit_proposal(
        self, session: ReactSession, submit: Callable[[], dict[str, Any]],
    ) -> dict[str, Any]:
        """Commit an accepted proposal and its stage checkpoint together."""

        with self.platform.store.transaction():
            result = submit()
            if result.get("status") == "accepted":
                transition = self._advance_structural_stage(session, submitted=True)
                complete = transition == "finish" and self._contract_correction(session) is None
                status = "completed" if complete else "in_progress"
                self._save_structural_progress(session, result, status=status)
            return result

    def after_submission(
        self, session: ReactSession, iteration: int, result: dict[str, Any], *, response: dict[str, Any] | None = None
    ) -> AgentTurn | None:
        if not self.applies(session):
            return session.finish(result, iterations=iteration, response=response)
        if stages := self.stages(session):
            if result.get("status") == "wait":
                self._advance_structural_stage(session, submitted=False)
            if session.stage_index >= len(stages):
                if correction := self._contract_correction(session):
                    self._apply_contract_correction(session, correction)
                else:
                    if result.get("status") == "wait":
                        self._save_structural_progress(session, status="completed")
                    return session.finish({**result, "task_status": "completed"}, iterations=iteration, response=response)
            if result.get("status") == "wait":
                self._save_structural_progress(session, status="in_progress")
            limit = self.proposal_limit(session)
            if limit and session.accepted_proposals >= limit:
                return session.finish(self.proposal_budget_rejection(), iterations=iteration, response=response)
            return None

        correction = self._contract_correction(session)
        if correction is not None:
            if (limit := self.proposal_limit(session)) and session.accepted_proposals >= limit:
                return session.finish(self.proposal_budget_rejection(), iterations=iteration, response=response)
            self._apply_contract_correction(session, correction)
            return None
        if not self._structural_required(session) and result.get("status") == "accepted":
            limit = self.proposal_limit(session)
            if not limit or session.accepted_proposals < limit:
                return None
        return session.finish({**result, "task_status": "completed"}, iterations=iteration, response=response)
