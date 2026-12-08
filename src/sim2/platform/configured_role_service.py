"""Authorize and commit the result of a configured Agent task."""

from __future__ import annotations

from dataclasses import dataclass

from typing import TYPE_CHECKING, Any

from .view.configured_role import compile_role_evidence, project_source
from ..world.evolution.agent_roles import result_event_type, role_task, role_task_id, role_task_tools, workflow_profile
from .service import PlatformService


if TYPE_CHECKING:
    from .events import EventService


@dataclass(eq=False, repr=False)
class ConfiguredRoleService(PlatformService):
    def task_inputs(self, role: str, task_type: str, task_id: str | None, source_id: int | None) -> tuple[dict | None, dict]:
        if type(source_id) is not int or task_id != role_task_id(role, task_type, source_id):
            return None, {"reason": "task_source_unavailable"}
        with self.store.read_transaction():
            repo = self.store.repositories
            _, profile = workflow_profile(repo.metadata.get("evolution", {}) or {}, role)
            task = (profile.get("tasks") or {}).get(task_type)
            if task is None:
                return None, {"reason": "task_source_unavailable"}
            row = repo.evolution.get_task(task_id)
            if (not row or row.get("status") != "claimed"
                    or (row["role"], row["task_type"], row.get("source_event_id")) != (role, task_type, source_id)):
                return None, {"reason": "task_not_claimed"}
            evidence, problem = compile_role_evidence(repo, task, source_id)
        if problem:
            return None, {"reason": problem, **{key: value for key, value in evidence.items() if key == "missing_world_fields"}}
        return {
            "instructions": profile.get("instructions", ""), "tools": role_task_tools(task),
            "brief": {"role": role, "role_objective": profile["objective"], "task": task_type,
                      "task_objective": task["objective"], "completion": task["completion"], **evidence},
        }, {}

    events: EventService

    def history(self, role: str, task_type: str, task_id: str | None, source_id: int | None) -> dict[str, Any]:
        with self.store.read_transaction():
            inputs, _ = self.task_inputs(role, task_type, task_id, source_id)
            repo = self.store.repositories
            task = role_task(repo.metadata.get("evolution", {}) or {}, role, task_type)
            if not inputs or not task or not task["history_limit"]:
                return self._reject("role_source", "No verified triggering receipt.")
            source = inputs["brief"]["source"]
            events = repo.events.recent_events_by_types(
                [source["event_type"]], before_event_id=source["event_id"], limit=task["history_limit"], public_only=True,
            )
            fields = task["inputs"]["source"]
            return {"status": "ok", "receipts": [item for event in events if (item := project_source(event, fields)) is not None]}

    def submit(
        self, role: str, task_type: str, task_id: str, source_id: int, choice: str, offered: dict[str, Any],
        *, model_call_id: int | None = None,
    ) -> dict[str, Any]:
        with self.store.transaction():
            repo = self.store.repositories
            task = role_task(repo.metadata.get("evolution", {}) or {}, role, task_type)
            expected_id = role_task_id(role, task_type, source_id)
            row = repo.evolution.get_task(task_id)
            if (task is None or task_id != expected_id or not row or row["status"] not in {"claimed", "completed"}
                    or (row["role"], row["task_type"], row.get("source_event_id")) != (role, task_type, source_id)):
                return self._reject("role_task", "Submit against the claimed task and its exact source event.")
            kind = result_event_type(role, task_type)
            previous = repo.events.recent_events_by_types([kind], limit=1, payload_fields={"source_event_id": source_id})
            if previous:
                receipt = previous[0]
                return {"status": "accepted", "event_id": receipt["event_id"], "choice": receipt["choice"]}
            if row["status"] != "claimed":
                return self._reject("role_task", "This task is already closed.")
            if choice not in offered.get("choices", {}):
                return self._reject("role_choice", "Choose an option shown in this session.")
            evidence, problem = compile_role_evidence(repo, task, source_id)
            if problem or choice not in evidence["choices"]:
                return self._reject("stale_role_evidence", "The world changed. A new task attempt needs a fresh briefing.")
            if any(offered.get(key) != evidence[key] for key in ("source", "world", "choices")):
                return self._reject("stale_role_evidence", "The evidence changed. A new attempt needs a fresh briefing.")
            receipt_id = self.events.append_role_result(
                kind, role, evidence["world_minute"],
                {"role": role, "task": task_type, "choice": choice, "source_event_id": source_id, "task_id": task_id,
                 "summary": evidence["choices"][choice],
                 **({"model_call_id": model_call_id} if model_call_id is not None else {})},
            )
            return {"status": "accepted", "event_id": receipt_id, "choice": choice}

    @staticmethod
    def _reject(check: str, message: str) -> dict[str, Any]:
        return {"status": "rejected", "failed_check": check, "message": message, "retryable": True}
