from __future__ import annotations

import copy
import json
from functools import lru_cache
from typing import Any

from ..behavior_snapshots import (
    PLAN_REFERENCE,
    finished_behavior_data,
    is_pinned_plan,
    pack_action_execution,
    pack_execution,
    resolve_action_definition,
    resolve_execution_plan,
)
from ..store import json_dumps
from ....world.action_variants import bind_action_kind
from ....world.execution_recipes import recipe_snapshots


@lru_cache(maxsize=32)
def _read_execution(serialized: str) -> dict[str, Any]:
    return json.loads(serialized)


class ActivityRepository:
    """Persistence owner for the configured activity domain."""

    def __init__(self, store: Any) -> None:
        self.store = store

    def last_behavior_minute(self, actor_id: str, behavior_id: str) -> int | None:
        row = self.store.connection.execute(
            "SELECT MAX(world_minute) AS minute FROM event_log "
            "WHERE actor_id=? AND event_type='behavior.completed' "
            "AND json_extract(data_json,'$.behavior_id')=?",
            (actor_id, behavior_id),
        ).fetchone()
        return int(row["minute"]) if row and row["minute"] is not None else None

    def last_action_completion(self, action_ids: set[str], *, player_id: str | None) -> int | None:
        """Find the last delivery for this player or the shared resident audience."""
        if not action_ids:
            return None
        placeholders = ",".join("?" for _ in action_ids)
        audience = "e.actor_id=?" if player_id else """
            EXISTS (SELECT 1 FROM agent_state a WHERE a.id=e.actor_id
                    AND COALESCE(json_extract(a.data_json,'$.role'),'')!='player')
        """
        row = self.store.connection.execute(
            "SELECT MAX(e.world_minute) FROM event_log e WHERE e.event_type='action.completed' "
            f"AND json_extract(e.data_json,'$.action_id') IN ({placeholders}) AND {audience}",
            (*sorted(action_ids), player_id) if player_id else tuple(sorted(action_ids)),
        ).fetchone()
        return row[0]

    def recent_generated_resident_actions(self, since_minute: int) -> list[dict[str, Any]]:
        return [dict(row) for row in self.store.connection.execute("""
            SELECT COALESCE(json_extract(d.data_json,'$.name'), d.id) AS action,
                   COUNT(*) AS completions, COUNT(DISTINCT e.actor_id) AS residents
            FROM event_log e
            JOIN action_def d ON d.id=json_extract(e.data_json,'$.action_id')
            JOIN agent_state a ON a.id=e.actor_id
            WHERE e.event_type='action.completed' AND e.world_minute>=?
              AND json_extract(d.data_json,'$.definition_source')='god_proposal'
              AND COALESCE(json_extract(a.data_json,'$.role'),'')!='player'
            GROUP BY d.id
            ORDER BY completions DESC, d.id LIMIT 5
        """, (since_minute,))]

    def put_bt_instance(self, execution_id: str, actor_id: str, behavior_id: str, status: str, current_node: int, data: dict[str, Any], started_minute: int, updated_minute: int) -> None:
        self.store.connection.execute(
            "INSERT OR REPLACE INTO bt_instance(execution_id,actor_id,behavior_id,status,current_node,data_json,started_minute,updated_minute) VALUES (?,?,?,?,?,?,?,?)",
            (execution_id, actor_id, behavior_id, status, int(current_node), pack_execution(self.store.connection, data), int(started_minute), int(updated_minute)),
        )

    def update_bt_instance(self, execution_id: str, *, status: str, current_node: int, updated_minute: int, data: dict[str, Any] | None = None) -> None:
        if data is None:
            self.store.connection.execute(
                "UPDATE bt_instance SET status=?,current_node=?,updated_minute=? WHERE execution_id=?",
                (status, int(current_node), updated_minute, execution_id),
            )
            return
        self.store.connection.execute(
            "UPDATE bt_instance SET status=?,current_node=?,data_json=?,updated_minute=? WHERE execution_id=?",
            (status, int(current_node), pack_execution(self.store.connection, data), int(updated_minute), execution_id),
        )

    def execution_plan(self, data: dict[str, Any]) -> dict[str, Any]:
        return resolve_execution_plan(self.store.connection, data)

    def get_behavior_instance(self, execution_id: str) -> dict[str, Any] | None:
        row = self.store.connection.execute(
            "SELECT data_json,current_node FROM bt_instance WHERE execution_id=?", (execution_id,),
        ).fetchone()
        return {"data": dict(_read_execution(row["data_json"])), "current_node": row["current_node"]} if row else None

    def resume_execution(self, execution_id: str, minute: int) -> None:
        self.store.connection.execute(
            "UPDATE action_instance SET status='running' WHERE execution_id=? AND status='paused'", (execution_id,),
        )
        self.store.connection.execute(
            "UPDATE bt_instance SET status='executing',updated_minute=? WHERE execution_id=?", (minute, execution_id),
        )

    def finish_bt_instance(
        self, execution_id: str, *, status: str, current_node: int, updated_minute: int,
        data: dict[str, Any], result_event_id: int,
    ) -> None:
        self.update_bt_instance(
            execution_id, status=status, current_node=current_node, updated_minute=updated_minute,
            data=finished_behavior_data(data, result_event_id),
        )

    def active_action_kinds(self, action_ids: set[str]) -> dict[str, set[tuple[str, str]]]:
        """Read registered Action kinds from unfinished execution plans."""

        result: dict[str, set[tuple[str, str]]] = {}
        rows = self.store.connection.execute(
            "SELECT actor_id,current_node,data_json FROM bt_instance WHERE status IN ('executing','paused')"
        )
        for row in rows:
            plan_data = json.loads(row["data_json"])
            plan = plan_data | self.execution_plan(plan_data)
            for action in (plan.get("actions") or [])[row["current_node"]:]:
                action_id = action.get("action_id")
                kind = (action.get("parameters") or {}).get("kind")
                if action_id in action_ids and isinstance(kind, str):
                    result.setdefault(row["actor_id"], set()).add((action_id, kind))
        return result

    def snapshot_active_definitions(self) -> None:
        """Pin definitions for unfinished activities from saves predating snapshots."""

        rows = self.store.connection.execute(
            "SELECT execution_id,behavior_id,data_json FROM bt_instance WHERE status IN ('executing','paused')"
        ).fetchall()
        if not rows:
            return
        definitions = self.store.repositories.entities
        behaviors = definitions.behavior_catalog()
        actions = {row["id"]: row for row in definitions.get_definitions("action_def")}
        for row in rows:
            data = json.loads(row["data_json"])
            if data.get(PLAN_REFERENCE):
                pinned = self.execution_plan(data)
                if is_pinned_plan(pinned):
                    continue
                data.update(copy.deepcopy(pinned))
                data.pop(PLAN_REFERENCE)
            if "behavior_snapshot" not in data:
                data["behavior_snapshot"] = behaviors.get(row["behavior_id"], {})
            for action in data.get("actions") or []:
                if "definition_snapshot" not in action and action.get("action_id") in actions:
                    action["definition_snapshot"] = bind_action_kind(actions[action["action_id"]], action.get("parameters") or {})
            if "recipe_snapshots" not in data:
                data["recipe_snapshots"] = recipe_snapshots(
                    data.get("actions") or [], data.get("parameters") or {},
                    recipes=lambda: self.store.repositories.entities.get_definitions("recipe_def"),
                )
            self.store.connection.execute(
                "UPDATE bt_instance SET data_json=? WHERE execution_id=?",
                (pack_execution(self.store.connection, data), row["execution_id"]),
            )

    def put_action_instance(self, action_instance_id: str, execution_id: str, actor_id: str, action_id: str, status: str, elapsed_minutes: int, remaining_minutes: int, data: dict[str, Any], started_minute: int, updated_minute: int) -> None:
        self.store.connection.execute(
            "INSERT OR REPLACE INTO action_instance(action_instance_id,execution_id,actor_id,action_id,status,elapsed_minutes,remaining_minutes,data_json,started_minute,updated_minute) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (action_instance_id, execution_id, actor_id, action_id, status, int(elapsed_minutes), int(remaining_minutes), pack_action_execution(self.store.connection, data), int(started_minute), int(updated_minute)),
        )

    def action_execution_definition(self, data: dict[str, Any]) -> dict[str, Any]:
        return resolve_action_definition(self.store.connection, data)

    def pending_recipe_actions(self) -> list[dict[str, Any]]:
        return [json.loads(row[0]) for row in self.store.connection.execute(
            """SELECT data_json FROM action_instance WHERE status IN ('running','paused')
               AND json_extract(data_json,'$.parameters.recipe_id') IS NOT NULL"""
        )]

    def set_action_status(self, action_id: str, status: str, minute: int, *, unfinished: bool = False) -> None:
        remaining = " AND remaining_minutes>0" if unfinished else ""
        self.store.connection.execute(
            "UPDATE action_instance SET status=?,updated_minute=? WHERE action_instance_id=?" + remaining,
            (status, minute, action_id),
        )

    def update_action_instance(
        self, action_instance_id: str, *, status: str, elapsed_minutes: int, remaining_minutes: int,
        updated_minute: int,
    ) -> None:
        if status in ("running", "paused"):
            self.store.connection.execute(
                "UPDATE action_instance SET status=?,elapsed_minutes=?,remaining_minutes=?,updated_minute=? WHERE action_instance_id=?",
                (status, int(elapsed_minutes), int(remaining_minutes), updated_minute, action_instance_id),
            )
            return
        self.store.connection.execute(
            """UPDATE action_instance SET status=?,elapsed_minutes=?,remaining_minutes=?,
               data_json=json_object('parameters',json_extract(data_json,'$.parameters')),
               updated_minute=? WHERE action_instance_id=?""",
            (status, int(elapsed_minutes), int(remaining_minutes), int(updated_minute), action_instance_id),
        )

    def put_exploration_result(self, agent_id: str, area_id: str, world_minute: int, data: dict[str, Any]) -> int:
        cur = self.store.connection.execute(
            "INSERT INTO exploration_result(agent_id,area_id,world_minute,data_json) VALUES (?,?,?,?)",
            (agent_id, area_id, int(world_minute), json_dumps(data)),
        )
        return int(cur.lastrowid)

    def advance_progress(self, owner_id: str, progress_key: str, amount: float, required: float, world_minute: int, data: dict[str, Any] | None = None) -> dict[str, Any]:
        row = self.store.connection.execute(
            "SELECT current_value,required_value,data_json FROM progress_state WHERE owner_id=? AND progress_key=?",
            (owner_id, progress_key),
        ).fetchone()
        before = float(row["current_value"]) if row else 0.0
        configured_required = float(row["required_value"]) if row else max(1.0, float(required))
        current = min(configured_required, before + float(amount))
        merged = json.loads(row["data_json"]) if row else {}
        merged.update(data or {})
        self.store.connection.execute(
            "INSERT INTO progress_state(owner_id,progress_key,current_value,required_value,data_json,updated_minute) VALUES (?,?,?,?,?,?) "
            "ON CONFLICT(owner_id,progress_key) DO UPDATE SET current_value=excluded.current_value,required_value=excluded.required_value,data_json=excluded.data_json,updated_minute=excluded.updated_minute",
            (owner_id, progress_key, current, configured_required, json_dumps(merged), int(world_minute)),
        )
        return {"owner_id": owner_id, "progress_key": progress_key, "before": before, "after": current, "required": configured_required, "completed": current >= configured_required, **merged}

    def get_progress(self, owner_id: str, progress_key: str) -> dict[str, Any] | None:
        row = self.store.connection.execute(
            "SELECT current_value,required_value,data_json,updated_minute FROM progress_state WHERE owner_id=? AND progress_key=?",
            (owner_id, progress_key),
        ).fetchone()
        if row is None:
            return None
        return {"owner_id": owner_id, "progress_key": progress_key, "current": row["current_value"], "required": row["required_value"], "updated_minute": row["updated_minute"], **json.loads(row["data_json"])}

    def list_progress(self, owner_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.store.connection.execute(
            "SELECT progress_key,current_value,required_value,data_json,updated_minute FROM progress_state WHERE owner_id=? ORDER BY updated_minute DESC,progress_key LIMIT ?",
            (owner_id, max(1, min(int(limit), 200))),
        ).fetchall()
        return [{"owner_id": owner_id, "progress_key": row["progress_key"], "current": row["current_value"], "required": row["required_value"], "updated_minute": row["updated_minute"], **json.loads(row["data_json"])} for row in rows]

    def put_capability_progress(self, agent_id: str, capability: str, delta: float, source: str, world_minute: int, data: dict[str, Any] | None = None) -> int:
        cur = self.store.connection.execute(
            "INSERT INTO capability_progress(agent_id,capability,delta,source,world_minute,data_json) VALUES (?,?,?,?,?,?)",
            (agent_id, capability, float(delta), source, int(world_minute), json_dumps(data or {})),
        )
        return int(cur.lastrowid)

    def last_capability_update(self, agent_id: str, capability: str) -> int | None:
        return self.store.connection.execute(
            "SELECT MAX(world_minute) FROM capability_progress WHERE agent_id=? AND capability=?", (agent_id, capability),
        ).fetchone()[0]

    def list_capability_progress(self, agent_id: str, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self.store.connection.execute(
            "SELECT id,capability,delta,source,world_minute,data_json FROM capability_progress WHERE agent_id=? ORDER BY id DESC LIMIT ?",
            (agent_id, max(1, min(int(limit), 100))),
        ).fetchall()
        return [{"id": row["id"], "capability": row["capability"], "delta": row["delta"], "source": row["source"], "world_minute": row["world_minute"], **json.loads(row["data_json"])} for row in rows]

    def capability_evidence(self, agent_id: str, capability: str, *, after_minute: int = -1) -> list[dict[str, Any]]:
        """Return successful, capability-specific evidence after the last review."""

        rows = self.store.connection.execute(
            "SELECT event_id,world_minute,data_json FROM event_log "
            "WHERE actor_id=? AND event_type='capability.evidence' AND world_minute>? "
            "AND json_extract(data_json,'$.capability')=? ORDER BY event_id",
            (str(agent_id), int(after_minute), str(capability)),
        ).fetchall()
        return [
            {"event_id": int(row["event_id"]), "world_minute": int(row["world_minute"]), **json.loads(row["data_json"])}
            for row in rows
        ]

