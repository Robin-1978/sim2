from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

from ....world.behavior.controllers import controller_mode
from ....world.evolution.agent_roles import actor_workflow, role_enabled, workflow_instance
from ..store import json_dumps


class EvolutionRepository:
    """Persistence owner for the configured evolution domain."""

    def __init__(self, store: Any) -> None:
        self.store = store

    def put_evolution_task(self, task_id: str, role: str, actor_id: str | None, task_type: str, due_minute: int, cadence_minutes: int, status: str = "scheduled", data: dict[str, Any] | None = None) -> None:
        if not role_enabled(self.store.repositories.metadata.get("evolution", {}) or {}, role):
            return
        self.store.connection.execute(
            "INSERT OR REPLACE INTO evolution_task(task_id,role,actor_id,task_type,due_minute,cadence_minutes,status,data_json) VALUES (?,?,?,?,?,?,?,?)",
            (task_id, role, actor_id, task_type, int(due_minute), int(cadence_minutes), status, json_dumps(data or {})),
        )

    def sync_recurring_task(self, task_id: str, role: str, actor_id: str | None, task_type: str, minute: int, cadence: int) -> None:
        """Keep cadence changes from resetting an existing task's progress."""

        row = self.store.connection.execute("SELECT status FROM evolution_task WHERE task_id=?", (task_id,)).fetchone()
        if cadence <= 0:
            self.store.connection.execute(
                "UPDATE evolution_task SET status='cancelled' WHERE task_id=? AND cadence_minutes>0 AND status IN ('scheduled','ready','claimed')",
                (task_id,),
            )
        elif row is None:
            self.put_evolution_task(task_id, role, actor_id, task_type, minute + cadence, cadence)
        elif row["status"] == "cancelled":
            self.store.connection.execute(
                "UPDATE evolution_task SET status='scheduled',due_minute=?,cadence_minutes=?,role=? WHERE task_id=?",
                (minute + cadence, cadence, role, task_id),
            )
        else:
            self.store.connection.execute("UPDATE evolution_task SET cadence_minutes=?,role=? WHERE task_id=?", (cadence, role, task_id))

    def sync_resident_cadence(self, agent: dict[str, Any], minute: int, schedule: dict[str, Any]) -> None:
        llm_resident = controller_mode(agent) == "llm"
        agent_id = str(agent["id"])
        evolution = self.store.repositories.metadata.get("evolution", {}) or {}
        turn_role = actor_workflow(evolution, agent, "resident_turn")
        turn_cadence = int(schedule.get("agent_turn_minutes", 0) or 0) if llm_resident else 0
        self.sync_recurring_task(f"turn:{agent_id}", turn_role, agent_id, "resident_turn", minute, turn_cadence)
        role = actor_workflow(evolution, agent, "resident_review")
        for prefix, task_type, key in (
            ("reflection", "daily_reflection", "agent_reflection_minutes"),
            ("innovation", "weekly_innovation", "agent_innovation_minutes"),
        ):
            cadence = int(schedule.get(key, 0) or 0) if llm_resident else 0
            self.sync_recurring_task(f"{prefix}:{agent_id}", role, agent_id, task_type, minute, cadence)

    def sync_world_cadence(self, evolution: dict[str, Any], minute: int) -> None:
        profiles = evolution.get("evolution", evolution).get("agent_roles", {})
        scheduled_ids = set()
        for name, profile in profiles.items():
            role = workflow_instance(evolution, name)
            for task, runtime in profile.get("task_runtime", {}).items():
                if cadence := runtime.get("every"):
                    task_id = f"cadence:{name}:{task}"
                    self.sync_recurring_task(task_id, role, None, task, minute, cadence)
                    scheduled_ids.add(task_id)
        rows = self.store.connection.execute(
            "SELECT task_id FROM evolution_task WHERE actor_id IS NULL AND cadence_minutes>0 "
            "AND status IN ('scheduled','ready','claimed')"
        ).fetchall()
        for row in rows:
            if row["task_id"] not in scheduled_ids:
                self.store.connection.execute("UPDATE evolution_task SET status='cancelled' WHERE task_id=?", (row["task_id"],))

    def due_evolution_tasks(self, world_minute: int) -> list[dict[str, Any]]:
        rows = self.store.connection.execute(
            "SELECT task_id,role,actor_id,task_type,due_minute,cadence_minutes,status,data_json FROM evolution_task WHERE due_minute<=? AND status='scheduled' ORDER BY due_minute,task_id",
            (int(world_minute),),
        ).fetchall()
        return [{"task_id": row["task_id"], "role": row["role"], "actor_id": row["actor_id"], "task_type": row["task_type"], "due_minute": row["due_minute"], "cadence_minutes": row["cadence_minutes"], "status": row["status"], **json.loads(row["data_json"])} for row in rows]

    def ready_evolution_tasks(self) -> list[dict[str, Any]]:
        rows = self.store.connection.execute(
            "SELECT task_id,role,actor_id,task_type,due_minute,cadence_minutes,status,data_json FROM evolution_task WHERE status='ready' ORDER BY due_minute,task_id",
        ).fetchall()
        return [{"task_id": row["task_id"], "role": row["role"], "actor_id": row["actor_id"], "task_type": row["task_type"], "due_minute": row["due_minute"], "cadence_minutes": row["cadence_minutes"], "status": row["status"], **json.loads(row["data_json"])} for row in rows]

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        record = self.task_record(task_id)
        if record is None:
            return None
        return {**record.pop("data"), **record}

    def task_record(self, task_id: str) -> dict[str, Any] | None:
        row = self.store.connection.execute(
            "SELECT role, actor_id, task_type, due_minute, status, data_json FROM evolution_task WHERE task_id=?", (task_id,),
        ).fetchone()
        if row is None:
            return None
        record = dict(row)
        try:
            data = json.loads(record.pop("data_json") or "{}")
        except (TypeError, ValueError):
            data = {}
        return {**record, "data": data if isinstance(data, dict) else {}}

    def task_status(self, task_id: str) -> str | None:
        row = self.store.connection.execute("SELECT status FROM evolution_task WHERE task_id=?", (task_id,)).fetchone()
        return row[0] if row else None

    def has_claimed_tasks(self) -> bool:
        return self.store.connection.execute("SELECT 1 FROM evolution_task WHERE status='claimed' LIMIT 1").fetchone() is not None

    def update_task_data(self, task_id: str, data: dict[str, Any]) -> None:
        self.store.connection.execute("UPDATE evolution_task SET data_json=? WHERE task_id=?", (json_dumps(data), task_id))

    def mark_evolution_task_ready(self, task_id: str) -> None:
        self.store.connection.execute("UPDATE evolution_task SET status='ready' WHERE task_id=? AND status='scheduled'", (task_id,))

    def cancel_task(self, task_id: str) -> None:
        self.store.connection.execute(
            "UPDATE evolution_task SET status='cancelled' WHERE task_id=? AND status IN ('scheduled','ready')", (task_id,),
        )

    def claim_evolution_task(self, task_id: str, world_minute: int) -> dict[str, Any] | None:
        row = self.store.connection.execute("SELECT task_id,role,actor_id,task_type,due_minute,cadence_minutes,status,data_json FROM evolution_task WHERE task_id=?", (task_id,)).fetchone()
        if row is None or row["status"] not in {"scheduled", "ready"} or row["due_minute"] > world_minute:
            return None
        data = json.loads(row["data_json"])
        if row["cadence_minutes"] and "occurrence" not in data:
            data["occurrence"] = uuid4().hex
        self.store.connection.execute(
            "UPDATE evolution_task SET status='claimed',data_json=? WHERE task_id=?", (json_dumps(data), task_id),
        )
        return {**data, "task_id": row["task_id"], "role": row["role"], "actor_id": row["actor_id"],
                "task_type": row["task_type"], "due_minute": row["due_minute"], "cadence_minutes": row["cadence_minutes"]}

    def recover_claimed_evolution_tasks(self, world_minute: int) -> list[str]:
        """Return tasks left claimed by a process that stopped unexpectedly.

        ``claimed`` is a transient hand-off state between the scheduler and an
        Agent session.  A provider failure is explicitly rescheduled by the
        runner, but a process crash can occur after the claim and before that
        cleanup.  On the next process start, due claimed tasks are safe to
        put back into the ready queue because this runtime has one logical
        evolution worker and does not execute a claimed task concurrently.
        """

        rows = self.store.connection.execute(
            "SELECT task_id FROM evolution_task "
            "WHERE status='claimed' AND due_minute<=? ORDER BY due_minute,task_id",
            (int(world_minute),),
        ).fetchall()
        task_ids = [str(row["task_id"]) for row in rows]
        if task_ids:
            self.store.connection.execute(
                "UPDATE evolution_task SET status='ready' "
                "WHERE status='claimed' AND due_minute<=?",
                (int(world_minute),),
            )
        return task_ids

    def reschedule_evolution_task(self, task_id: str, due_minute: int, data: dict[str, Any] | None = None) -> None:
        if data is None:
            self.store.connection.execute(
                "UPDATE evolution_task SET due_minute=?,status='scheduled' WHERE task_id=?",
                (int(due_minute), task_id),
            )
            return
        self.store.connection.execute(
            "UPDATE evolution_task SET due_minute=?,status='scheduled',data_json=? WHERE task_id=?",
            (int(due_minute), json_dumps(data), task_id),
        )

    def close_behavior_assignment_wake(self, actor_id: str, behavior_id: str, source_event_id: int) -> None:
        self.store.connection.execute(
            """UPDATE evolution_task SET status='completed'
               WHERE task_id=? AND actor_id=? AND task_type=? AND status IN ('ready','scheduled')""",
            (f"agent_decision:event:{source_event_id}:{actor_id}", actor_id, f"behavior_assigned:{behavior_id}"),
        )

    def complete_evolution_task(self, task_id: str, completed_minute: int) -> None:
        row = self.store.connection.execute("SELECT cadence_minutes,data_json FROM evolution_task WHERE task_id=?", (task_id,)).fetchone()
        if row is None:
            return
        try:
            data = json.loads(row["data_json"] or "{}")
        except (TypeError, ValueError, json.JSONDecodeError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        data.pop("retry_count", None)
        data.pop("last_retry_reason", None)
        data.pop("occurrence", None)
        if int(row["cadence_minutes"]) <= 0:
            self.store.connection.execute(
                "UPDATE evolution_task SET status='completed',data_json=? WHERE task_id=?",
                (json_dumps(data), task_id),
            )
            return
        self.store.connection.execute(
            "UPDATE evolution_task SET due_minute=?,status='scheduled',data_json=? WHERE task_id=?",
            (int(completed_minute) + int(row["cadence_minutes"]), json_dumps(data), task_id),
        )

    def create_intent(self, intent_id: str, actor_id: str, intent_type: str, data: dict[str, Any], world_minute: int) -> None:
        self.store.connection.execute(
            "INSERT INTO intent(intent_id,actor_id,intent_type,status,data_json,created_minute) VALUES (?,?,?,?,?,?)",
            (intent_id, actor_id, intent_type, "received", json_dumps(data), world_minute),
        )

    def finish_intent(self, intent_id: str, status: str, result: dict[str, Any]) -> None:
        self.store.connection.execute(
            "UPDATE intent SET status=?, result_json=? WHERE intent_id=?",
            (status, json_dumps(result), intent_id),
        )

    def get_intent(self, intent_id: str) -> dict[str, Any] | None:
        row = self.store.connection.execute(
            "SELECT intent_id,actor_id,intent_type,status,data_json,result_json FROM intent WHERE intent_id=?",
            (intent_id,),
        ).fetchone()
        if row is None:
            return None
        return {
            "intent_id": row["intent_id"],
            "actor_id": row["actor_id"],
            "intent_type": row["intent_type"],
            "status": row["status"],
            "data": json.loads(row["data_json"]),
            "result": json.loads(row["result_json"]) if row["result_json"] else None,
        }

    def put_world_proposal(
        self,
        proposal_id: str,
        intent_id: str,
        actor_id: str,
        change_type: str,
        status: str,
        created_minute: int,
        evaluation_due_minute: int,
        expected: dict[str, Any] | list[Any] | None,
        result: dict[str, Any] | None = None,
    ) -> None:
        self.store.connection.execute(
            "INSERT OR REPLACE INTO world_proposal(proposal_id,intent_id,actor_id,change_type,status,created_minute,evaluation_due_minute,expected_json,observed_json,result_json,updated_minute) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                str(proposal_id), str(intent_id), str(actor_id), str(change_type), str(status), int(created_minute), int(evaluation_due_minute),
                json_dumps(expected or {}), json_dumps({}), json_dumps(result or {}), int(created_minute),
            ),
        )

    def list_world_proposals(self, *, status: str | None = None, limit: int = 20, due_by: int | None = None) -> list[dict[str, Any]]:
        query = "SELECT proposal_id,intent_id,actor_id,change_type,status,created_minute,evaluation_due_minute,expected_json,observed_json,result_json,updated_minute FROM world_proposal"
        args: list[Any] = []
        filters = []
        if status:
            filters.append("status=?")
            args.append(str(status))
        if due_by is not None:
            filters.append("evaluation_due_minute<=?")
            args.append(due_by)
        if filters:
            query += " WHERE " + " AND ".join(filters)
        order = "evaluation_due_minute,created_minute" if due_by is not None else "created_minute DESC"
        query += f" ORDER BY {order},proposal_id LIMIT ?"
        args.append(max(1, min(int(limit), 100)))
        rows = self.store.connection.execute(query, tuple(args)).fetchall()
        return [
            {
                "proposal_id": row["proposal_id"], "intent_id": row["intent_id"], "actor_id": row["actor_id"],
                "change_type": row["change_type"], "status": row["status"], "created_minute": row["created_minute"],
                "evaluation_due_minute": row["evaluation_due_minute"], "expected": json.loads(row["expected_json"] or "{}"),
                "observed": json.loads(row["observed_json"] or "{}"), "result": json.loads(row["result_json"] or "{}"),
                "updated_minute": row["updated_minute"],
            }
            for row in rows
        ]

    def update_world_proposal(self, proposal_id: str, status: str, observed: dict[str, Any], result: dict[str, Any], updated_minute: int) -> None:
        self.store.connection.execute(
            "UPDATE world_proposal SET status=?,observed_json=?,result_json=?,updated_minute=? WHERE proposal_id=?",
            (str(status), json_dumps(observed or {}), json_dumps(result or {}), int(updated_minute), str(proposal_id)),
        )

