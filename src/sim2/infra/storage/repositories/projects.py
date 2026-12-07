from __future__ import annotations

import json
from typing import Any

from ....world.evolution.project import project_milestones
from ..store import json_dumps


class ProjectRepository:
    """Persist the current project and bounded milestones for each owner."""

    def __init__(self, store: Any) -> None:
        self.store = store

    def revision(self, role: str, owner: str) -> int:
        with self.store._write_lock:
            row = self.store.connection.execute(
                "SELECT MAX(revision) FROM agent_project WHERE role=? AND owner=?", (role, owner),
            ).fetchone()
        return int(row[0] or 0)

    def get(self, role: str, owner: str, key: str = "") -> dict | None:
        with self.store._write_lock:
            row = self.store.connection.execute(
                """SELECT data_json FROM agent_project WHERE role=? AND owner=? AND (?='' OR project_key=?)
                   ORDER BY CASE WHEN status IN ('active','blocked') THEN 0 WHEN status='queued' THEN 1
                                 WHEN status='paused' THEN 2 ELSE 3 END, revision DESC LIMIT 1""",
                (role, owner, key, key),
            ).fetchone()
        return json.loads(row[0]) if row else None

    def unfinished(self, role: str, owner: str) -> list[dict]:
        with self.store._write_lock:
            rows = self.store.connection.execute(
                """SELECT data_json FROM agent_project WHERE role=? AND owner=?
                   AND status IN ('active','blocked','queued','paused') ORDER BY revision DESC""", (role, owner),
            ).fetchall()
        return [json.loads(row[0]) for row in rows]

    def milestones(self, role: str, owner: str) -> list[dict]:
        with self.store._write_lock:
            rows = self.store.connection.execute(
                """SELECT data_json FROM agent_project WHERE role=? AND owner=? AND status='completed'
                   ORDER BY revision DESC LIMIT 8""", (role, owner),
            ).fetchall()
        return [milestone for row in rows for milestone in project_milestones(json.loads(row[0]))]

    def save(self, role: str, owner: str, plan: dict) -> None:
        step = next(iter(plan.get("remaining", [])), {})
        self.store.connection.execute(
            """INSERT INTO agent_project(role,owner,project_key,revision,status,next_event,deadline,review_at,data_json)
               VALUES (?,?,?,?,?,?,?,?,?)
               ON CONFLICT(role,owner,project_key) DO UPDATE SET revision=excluded.revision,
                   status=excluded.status,next_event=excluded.next_event,
                   deadline=excluded.deadline,review_at=excluded.review_at,data_json=excluded.data_json""",
            (role, owner, plan["key"], plan["revision"], plan["status"], step.get("event"), plan.get("deadline"),
             plan.get("review_at"), json_dumps(plan)),
        )

    def watching(self, event: str, actor: str | None) -> list[tuple[str, str, dict]]:
        rows = self.store.connection.execute(
            """SELECT role,owner,data_json FROM agent_project WHERE next_event=? AND owner IN (?, '')
               AND status IN ('active','blocked') ORDER BY role,owner""", (event, actor),
        ).fetchall()
        return [(row[0], row[1], json.loads(row[2])) for row in rows]

    def due(self, minute: int) -> list[tuple[str, str, dict]]:
        rows = self.store.connection.execute(
            """SELECT role,owner,data_json FROM agent_project WHERE deadline<=?
               AND status IN ('active','blocked','paused','queued') ORDER BY role,owner""", (minute,),
        ).fetchall()
        return [(row[0], row[1], json.loads(row[2])) for row in rows]

    def reviews_due(self, minute: int) -> list[tuple[str, str, dict]]:
        rows = self.store.connection.execute(
            """SELECT role,owner,data_json FROM agent_project WHERE review_at<=?
               AND status IN ('active','blocked') ORDER BY role,owner""", (minute,),
        ).fetchall()
        return [(row[0], row[1], json.loads(row[2])) for row in rows]

    def all_current(self) -> list[tuple[str, str, dict]]:
        with self.store._write_lock:
            rows = self.store.connection.execute(
                """SELECT role,owner,data_json FROM agent_project p WHERE p.status IN ('active','blocked','queued','paused')
                   OR (p.status='completed' AND p.revision=(SELECT MAX(c.revision) FROM agent_project c
                       WHERE c.role=p.role AND c.owner=p.owner AND c.status='completed'))
                   ORDER BY role,owner,revision DESC""",
            ).fetchall()
        return [(row[0], row[1], json.loads(row[2])) for row in rows]
