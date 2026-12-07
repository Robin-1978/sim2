"""Authorize and commit the result of a configured Agent task."""

from __future__ import annotations

from typing import Any

from ..agents.context.configured_role import compile_role_evidence
from ..world.evolution.agent_roles import result_event_type, role_task, role_task_id
from .services import PlatformService


class ConfiguredRoleService(PlatformService):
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
            receipt_id = self._context.services["events"].append_role_result(
                kind, role, evidence["world_minute"],
                {"role": role, "task": task_type, "choice": choice, "source_event_id": source_id, "task_id": task_id,
                 "summary": evidence["choices"][choice],
                 **({"model_call_id": model_call_id} if model_call_id is not None else {})},
            )
            return {"status": "accepted", "event_id": receipt_id, "choice": choice}

    @staticmethod
    def _reject(check: str, message: str) -> dict[str, Any]:
        return {"status": "rejected", "failed_check": check, "message": message, "retryable": True}
