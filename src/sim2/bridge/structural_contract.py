"""Render structural task progress and compact structural tool history."""

from __future__ import annotations

from typing import Any, Callable, TYPE_CHECKING

from ..agents.session import AgentTurn
from ..platform.structural_tasks import StructuralProgress, StructuralTask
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

    def restore(self, session: ReactSession, claim: dict[str, Any]) -> None:
        if not self.applies(session):
            return
        task = StructuralTask(
            session.actor_id, session.task_type, session.context.get("evolution_trigger") or {},
            session.context.get("season_plan") or {}, session.evolution_task_id,
            str(claim.get("claim_token") or ""), str(claim.get("occurrence") or ""),
        )
        progress = self.platform.structural_progress(task)
        session.structural_task = task
        session.structural_progress = progress
        session.stage_index = progress.stage_index
        if progress.accepted:
            session.messages.append({
                "role": "user",
                "content": "Structural progress already accepted: " + ", ".join(progress.accepted[-12:]) + ". Continue from the current stage.",
            })
        self._show_missing(session, progress)

    def commit_proposal(self, session: ReactSession, submit: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        result, progress = self.platform.commit_structural_intent(session.structural_task, session.structural_progress, submit)
        session.structural_progress = progress
        session.stage_index = progress.stage_index
        return result

    @staticmethod
    def _show_missing(session: ReactSession, progress: StructuralProgress) -> None:
        stages = session.structural_task.stages
        if progress.stage_missing:
            index = progress.stage_index
            missing = progress.stage_missing
            message = (
                f"Structural stage {index + 1}/{len(stages)}: {stages[index].get('instruction') or ''}"
                + " Missing: " + ", ".join(missing) + ". Submit the next proposal for this stage."
            )
        elif progress.missing:
            missing = progress.missing
            message = (
                "The structural contract is incomplete. Missing: " + ", ".join(missing)
                + ". Submit the missing proposals now; do not wait until every required item exists."
            )
        else:
            session.context.pop("contract_missing", None)
            return
        correction = {"status": "incomplete", "failed_check": "required_content", "missing": missing, "message": message}
        session.last_result = correction
        session.context["last_platform_result"] = correction
        session.context["contract_missing"] = missing
        session.messages.append({"role": "user", "content": message})

    @staticmethod
    def stages(session: ReactSession) -> list[dict[str, Any]]:
        return session.structural_task.stages if session.structural_task else []

    @staticmethod
    def proposal_limit(session: ReactSession) -> int:
        return session.structural_task.proposal_limit if session.structural_task else 0

    @staticmethod
    def proposal_budget_rejection() -> dict[str, Any]:
        return {"status": "rejected", "task_status": "incomplete", "failed_check": "proposal_budget", "retryable": True, "message": "The accepted proposal limit for this task has been reached."}

    def after_submission(
        self, session: ReactSession, iteration: int, result: dict[str, Any], *, response: dict[str, Any] | None = None,
    ) -> AgentTurn | None:
        if not self.applies(session) or result.get("task_status") == "completed":
            return session.finish(result, iterations=iteration, response=response)
        self._show_missing(session, session.structural_progress)
        limit = self.proposal_limit(session)
        if limit and session.accepted_proposals >= limit:
            return session.finish(self.proposal_budget_rejection(), iterations=iteration, response=response)
        return None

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
