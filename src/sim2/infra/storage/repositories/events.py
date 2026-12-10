from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from ....world.growth_evidence import GrowthEvent, GrowthEvidence
from ....world.visibility import PARTICIPANT_FIELDS, PRIVATE_EVENT_FIELDS, PRIVATE_EVENT_PREFIXES
from ..store import json_dumps


UNRESTRICTED_AUDIENCE = (
    "(COALESCE(json_type(data_json,'$.audience'),'null')='null' OR json_extract(data_json,'$.audience')='[]')"
)
PUBLIC_PAYLOAD = " AND ".join((
    "COALESCE(json_extract(data_json,'$.visibility'),'public')='public'",
    *(f"COALESCE(json_extract(data_json,'$.{field}'), '') IN ('', 0)" for field in PRIVATE_EVENT_FIELDS),
))
PUBLIC_EVENT = " AND ".join((
    UNRESTRICTED_AUDIENCE, PUBLIC_PAYLOAD,
    *(f"event_type NOT GLOB '{prefix}*'" for prefix in PRIVATE_EVENT_PREFIXES),
))
OBSERVER_EVENT_TYPES = ("trade.completed",)



def _personal_event_filter(agent_id: str) -> tuple[str, list[str]]:
    references = [f"json_extract(data_json,'$.{field}')=?" for field in PARTICIPANT_FIELDS]
    observed = "(json_type(data_json,'$.observed_by')='array' AND EXISTS (SELECT 1 FROM json_each(data_json,'$.observed_by') WHERE value=?))"
    audience = "(json_type(data_json,'$.audience')='array' AND EXISTS (SELECT 1 FROM json_each(data_json,'$.audience') WHERE value=?))"
    clause = f"(actor_id=? OR {audience} OR ({UNRESTRICTED_AUDIENCE} AND ({' OR '.join([*references, observed])})))"
    return clause, [agent_id] * (3 + len(references))


class EventsRepository:
    """Persistence owner for the configured events domain."""

    def __init__(self, store: Any) -> None:
        self.store = store
        self._commission = ContextVar("sim2_commission", default=None)

    @contextmanager
    def record_commission(self, plan_id: str, task_id: str) -> Iterator[None]:
        token = self._commission.set((plan_id, task_id))
        try:
            yield
        finally:
            self._commission.reset(token)

    def iter_records(
        self, event_types: list[str] | tuple[str, ...] = (), *, after: int | None = None,
        since: int | None = None, through: int | None = None, limit: int | None = None,
        newest_first: bool = False,
    ) -> Iterator[dict[str, Any]]:
        """Read stored receipts in commit order, keeping payload and indexed fields separate."""
        clauses = []
        params: list[Any] = []
        if event_types:
            clauses.append(f"event_type IN ({','.join('?' for _ in event_types)})")
            params.extend(event_types)
        for clause, value in (("event_id>?", after), ("world_minute>=?", since), ("world_minute<=?", through)):
            if value is not None:
                clauses.append(clause)
                params.append(value)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        order = " DESC" if newest_first else " ASC"
        bound = " LIMIT ?" if limit is not None else ""
        if limit is not None:
            params.append(limit)
        rows = self.store.connection.execute(
            "SELECT event_id,event_type,actor_id,world_minute,data_json FROM event_log" + where
            + " ORDER BY event_id" + order + bound, params,
        )
        for row in rows:
            record = dict(row)
            try:
                record["data"] = json.loads(record.pop("data_json") or "{}")
            except (TypeError, ValueError):
                record["data"] = None
            yield record

    def newest_minute(self, event_types: tuple[str, ...]) -> int | None:
        placeholders = ",".join("?" for _ in event_types)
        return self.store.connection.execute(
            f"SELECT MAX(world_minute) FROM event_log WHERE event_type IN ({placeholders})", event_types,
        ).fetchone()[0]

    def has_event_after(self, event_types: set[str], event_id: int) -> bool:
        if not event_types:
            return False
        placeholders = ",".join("?" for _ in event_types)
        return self.store.connection.execute(
            f"SELECT 1 FROM event_log WHERE event_id>? AND event_type IN ({placeholders}) LIMIT 1",
            (event_id, *sorted(event_types)),
        ).fetchone() is not None

    def sales_units_since(self, event_type: str, minute: int) -> float | None:
        return self.store.connection.execute(
            "SELECT SUM(json_extract(data_json, '$.units')) FROM event_log WHERE event_type=? AND world_minute>?",
            (event_type, minute),
        ).fetchone()[0]

    def proposal_window_event_counts(self, start: int, end: int, cursor: int) -> list[dict[str, Any]]:
        return [dict(row) for row in self.store.connection.execute(
            """SELECT event_type, COUNT(*) AS total FROM event_log
               WHERE world_minute BETWEEN ? AND ? AND event_id>?
                 AND event_type NOT IN ('world_minute.advanced','evolution.task_due')
               GROUP BY event_type ORDER BY event_type""", (start, end, cursor),
        )]

    def first_rule_followup(self, start: int, end: int, cursor: int, expected_rule: str) -> int | None:
        row = self.store.connection.execute(
            """SELECT done.event_id FROM event_log AS done
               WHERE done.event_type='behavior.completed'
                 AND done.world_minute BETWEEN ? AND ? AND done.event_id>?
                 AND EXISTS (
                   SELECT 1 FROM json_each(done.data_json,'$.outcome.rule_followups') AS followup
                   WHERE followup.type='object' AND json_extract(followup.value,'$.rule_id')=?
                 )
               ORDER BY done.event_id LIMIT 1""", (start, end, cursor, expected_rule),
        ).fetchone()
        return int(row["event_id"]) if row else None

    @staticmethod
    def _growth_evidence(row: sqlite3.Row | None) -> GrowthEvidence:
        if row is None:
            return GrowthEvidence()
        return GrowthEvidence(
            registration=row["registration"], registered_minute=row["registered_minute"],
            commission_task_id=row["commission_task_id"] or "", outcome=row["outcome"],
            first_use=row["outcome"], first_use_minute=row["observed_minute"], use_event_ids=[row["outcome"]],
        )

    def first_generated_behavior_evidence(self, cursor: int, start: int, expires: int, action_id: str | None, plan_id: str) -> GrowthEvidence:
        row = self.store.connection.execute(
            """SELECT created.event_id AS registration, created.world_minute AS registered_minute,
                      json_extract(created.data_json,'$.commission_task_id') AS commission_task_id,
                      used.event_id AS outcome, used.world_minute AS observed_minute FROM event_log AS created
               JOIN event_log AS used ON used.event_type='behavior.completed' AND used.event_id>created.event_id
                 AND json_extract(used.data_json,'$.behavior_id')=json_extract(created.data_json,'$.definition_id')
               WHERE created.event_type='definition.registered'
                 AND (?1='' OR COALESCE(json_extract(created.data_json,'$.commission_plan_id'),?1)=?1)
                 AND created.event_id>? AND created.world_minute>=? AND used.world_minute<=?
                 AND json_extract(created.data_json,'$.definition_type')='behavior'
                 AND used.actor_id IN (SELECT id FROM agent_state)
                 AND (? IS NULL OR EXISTS (
                   SELECT 1 FROM event_log AS action WHERE action.event_type='action.completed'
                     AND json_extract(action.data_json,'$.execution_id')=json_extract(used.data_json,'$.execution_id')
                     AND json_extract(action.data_json,'$.action_id')=?
                 )) ORDER BY used.event_id LIMIT 1""",
            (plan_id, cursor, start, expires, action_id, action_id),
        ).fetchone()
        return self._growth_evidence(row)

    def first_generated_location_evidence(self, cursor: int, start: int, expires: int, plan_id: str) -> GrowthEvidence:
        row = self.store.connection.execute(
            """SELECT created.event_id AS registration, created.world_minute AS registered_minute,
                      json_extract(created.data_json,'$.commission_task_id') AS commission_task_id,
                      used.event_id AS outcome, used.world_minute AS observed_minute FROM event_log AS created
               JOIN event_log AS used ON used.event_type='behavior.completed' AND used.event_id>created.event_id
                 AND json_extract(used.data_json,'$.outcome.delta.location.after')=json_extract(created.data_json,'$.entity_id')
               WHERE created.event_type='entity.created'
                 AND (?1='' OR COALESCE(json_extract(created.data_json,'$.commission_plan_id'),?1)=?1)
                 AND created.event_id>? AND created.world_minute>=? AND used.world_minute<=?
                 AND json_extract(created.data_json,'$.entity_type')='location' AND used.actor_id IN (SELECT id FROM agent_state)
               ORDER BY used.event_id LIMIT 1""",
            (plan_id, cursor, start, expires),
        ).fetchone()
        return self._growth_evidence(row)

    def first_generated_resource_evidence(self, cursor: int, start: int, expires: int, resource_types: list[str], plan_id: str) -> GrowthEvidence:
        row = self.store.connection.execute(
            """SELECT created.event_id AS registration, created.world_minute AS registered_minute,
                      json_extract(created.data_json,'$.commission_task_id') AS commission_task_id,
                      completed.event_id AS outcome, completed.world_minute AS observed_minute FROM event_log AS created
               JOIN event_log AS changed ON changed.event_type='resource.changed' AND changed.event_id>created.event_id
                 AND json_extract(changed.data_json,'$.resource_id')=json_extract(created.data_json,'$.entity_id')
               JOIN event_log AS completed ON completed.event_type='behavior.completed' AND completed.event_id>changed.event_id
                 AND completed.actor_id=changed.actor_id
                 AND json_extract(completed.data_json,'$.execution_id')=json_extract(changed.data_json,'$.execution_id')
               WHERE created.event_type='entity.created'
                 AND (?1='' OR COALESCE(json_extract(created.data_json,'$.commission_plan_id'),?1)=?1)
                 AND created.event_id>? AND created.world_minute>=? AND completed.world_minute<=?
                 AND json_extract(created.data_json,'$.entity_type') IN (SELECT value FROM json_each(?))
                 AND json_extract(changed.data_json,'$.before')<>json_extract(changed.data_json,'$.after')
                 AND completed.actor_id IN (SELECT id FROM agent_state)
               ORDER BY completed.event_id LIMIT 1""",
            (plan_id, cursor, start, expires, json.dumps(resource_types)),
        ).fetchone()
        return self._growth_evidence(row)

    def first_observed_rule_evidence(self, cursor: int, start: int, expires: int, plan_id: str) -> GrowthEvidence:
        row = self.store.connection.execute(
            """SELECT created.event_id AS registration, created.world_minute AS registered_minute,
                      json_extract(created.data_json,'$.commission_task_id') AS commission_task_id,
                      used.event_id AS outcome, used.world_minute AS observed_minute FROM event_log AS created
               JOIN event_log AS used ON used.event_type='world.proposal.evaluated' AND used.event_id>created.event_id
                 AND json_extract(used.data_json,'$.proposal_id')=json_extract(created.data_json,'$.proposal_id')
               WHERE created.event_type='world.change.rule'
                 AND (?1='' OR COALESCE(json_extract(created.data_json,'$.commission_plan_id'),?1)=?1)
                 AND created.event_id>? AND created.world_minute>=? AND used.world_minute<=?
                 AND json_extract(used.data_json,'$.status')='observed'
               ORDER BY used.event_id LIMIT 1""",
            (plan_id, cursor, start, expires),
        ).fetchone()
        return self._growth_evidence(row)

    def append_event(self, event_type: str, actor_id: str | None, world_minute: int, data: dict[str, Any]) -> int:
        data = dict(data)
        data.pop("commission_plan_id", None)
        data.pop("commission_task_id", None)
        if commission := self._commission.get():
            data["commission_plan_id"], data["commission_task_id"] = commission
        metadata = self.store.repositories.metadata
        data["world_instance_id"] = metadata.instance_id()
        data.setdefault("world_revision", int(self.store.repositories.metadata.get("world_revision", 0) or 0))
        if data.get("intent_id") and not data.get("causation_id"):
            data["causation_id"] = str(data["intent_id"])
        if data.get("execution_id") and not data.get("correlation_id"):
            data["correlation_id"] = str(data["execution_id"])
        elif data.get("intent_id") and not data.get("correlation_id"):
            data["correlation_id"] = str(data["intent_id"])
        cur = self.store.connection.execute(
            "INSERT INTO event_log(event_type,actor_id,world_minute,data_json) VALUES (?,?,?,?)",
            (event_type, actor_id, world_minute, json_dumps(data)),
        )
        return int(cur.lastrowid)

    def recent_events(self, *, limit: int = 20, exclude_types: tuple[str, ...] = (), public_only: bool = False) -> list[dict[str, Any]]:
        """Return the newest events, optionally skipping bookkeeping types such as the minute tick."""

        filters = [PUBLIC_EVENT] if public_only else []
        if exclude_types:
            filters.append(f"event_type NOT IN ({','.join('?' for _ in exclude_types)})")
        event_filter = "WHERE " + " AND ".join(filters) + " " if filters else ""
        rows = self.store.connection.execute(
            f"SELECT event_id,event_type,actor_id,world_minute,data_json FROM event_log {event_filter}ORDER BY event_id DESC LIMIT ?",
            (*exclude_types, max(1, min(int(limit), 10000))),
        ).fetchall()
        return [{**json.loads(row["data_json"]), "event_id": row["event_id"], "event_type": row["event_type"], "actor_id": row["actor_id"], "world_minute": row["world_minute"]} for row in rows]

    def recent_observer_events(self, *, limit: int = 20) -> list[dict[str, Any]]:
        """Return public events plus completed trades for redacted observer telemetry.

        Completed trades carry participant ids for actor-facing evidence, so the
        generic public-event filter treats their payload as private. Observer
        telemetry needs the event itself while the API removes those fields
        before returning it to a client.
        """

        bounded_limit = max(1, min(int(limit), 100))
        events = self.recent_events(limit=bounded_limit, public_only=True)
        trades = self.recent_events_by_types(OBSERVER_EVENT_TYPES, limit=bounded_limit)
        events.extend(
            event
            for event in trades
            if event.get("visibility") in (None, "public")
            and event.get("audience") in (None, [])
            and not event.get("private")
        )
        return sorted(
            {int(event["event_id"]): event for event in events}.values(),
            key=lambda event: int(event["event_id"]),
            reverse=True,
        )[:bounded_limit]

    def audible_events(
        self, agent_id: str, location: str, types: tuple[str, ...], prefixes: tuple[str, ...], limit: int,
    ) -> list[dict[str, Any]]:
        if not types and not prefixes:
            return []
        allowed = []
        params: list[Any] = []
        if types:
            allowed.append(f"event_type IN ({','.join('?' for _ in types)})")
            params.extend(types)
        for prefix in prefixes:
            allowed.append("substr(event_type, 1, ?) = ?")
            params.extend((len(prefix), prefix))
        personal, people = _personal_event_filter(agent_id)
        public_sound = (
            f"({UNRESTRICTED_AUDIENCE} AND (json_extract(data_json,'$.visibility')='public' "
            "OR (event_type NOT IN ('dialogue.completed','trade.offer_created','trade.countered','trade.completed') "
            "AND json_extract(data_json,'$.visibility') IS NULL)))"
        )
        rows = self.store.connection.execute(
            "SELECT event_id,event_type,world_minute,data_json FROM event_log "
            "WHERE event_type NOT GLOB 'runtime.*' AND event_type != 'llm.call' "
            f"AND ({' OR '.join(allowed)}) AND ({personal} OR {public_sound}) "
            "AND (COALESCE(NULLIF(json_extract(data_json,'$.location_id'),''), "
            "json_extract(data_json,'$.payload.location_id'))=? "
            f"OR ({UNRESTRICTED_AUDIENCE} AND json_extract(data_json,'$.visibility')='public' "
            "AND json_extract(data_json,'$.broadcast')=1)) "
            "ORDER BY event_id DESC LIMIT ?", (*params, *people, location, limit),
        )
        return [{**json.loads(row["data_json"]), "event_id": row["event_id"], "event_type": row["event_type"],
                 "world_minute": row["world_minute"]} for row in rows]

    def player_actor_receipts(self, actors: tuple[str, ...], event_types: tuple[str, ...], player_id: str) -> list[dict[str, Any]]:
        """Latest published changes by selected actors, filtered for this reader before limiting."""
        rows = self.store.connection.execute(
            "SELECT event_id,event_type,actor_id,world_minute,data_json FROM event_log "
            f"WHERE actor_id IN ({','.join('?' for _ in actors)}) "
            f"AND event_type IN ({','.join('?' for _ in event_types)}) "
            f"AND ((({UNRESTRICTED_AUDIENCE} OR (event_type='story.beat.activated' "
            "AND json_extract(data_json,'$.public_summary')!='')) "
            "AND COALESCE(json_extract(data_json,'$.visibility'),'public')='public') "
            "OR EXISTS (SELECT 1 FROM json_each(data_json,'$.audience') WHERE value=?)) "
            "ORDER BY event_id DESC LIMIT 3", (*actors, *event_types, player_id),
        )
        return [{**json.loads(row["data_json"]), "event_id": row["event_id"], "event_type": row["event_type"],
                 "actor_id": row["actor_id"], "world_minute": row["world_minute"]} for row in rows]

    def pending_interactions(self, *, limit: int = 100, after: int = 0) -> list[dict[str, Any]]:
        cursor = int(self.store.repositories.metadata.get("interaction_event_cursor", 0) or 0)
        rows = self.store.connection.execute(
            """
            SELECT e.event_id, e.event_type, e.actor_id, e.world_minute, e.data_json
            FROM event_log AS e
            WHERE e.event_id > ? AND e.event_type IN ('dialogue.completed','trade.offer_created','trade.countered')
              AND json_extract(e.data_json, '$.reply_mode') IS NOT 'offline'
              AND NOT EXISTS (SELECT 1 FROM interaction_claim AS c WHERE c.event_id = e.event_id)
            ORDER BY e.event_id LIMIT ?
            """,
            (max(cursor, after), limit),
        ).fetchall()
        return [{**json.loads(row["data_json"]), "event_id": row["event_id"], "event_type": row["event_type"],
                 "actor_id": row["actor_id"], "world_minute": row["world_minute"]} for row in rows]

    def complete_interaction(self, event_id: int, world_minute: int) -> None:
        """Acknowledge consumption in the caller's transaction."""

        self.store.connection.execute(
            "INSERT OR IGNORE INTO interaction_claim(event_id, claimed_minute) VALUES (?, ?)",
            (event_id, world_minute),
        )

    def latest_event_id(self, through_minute: int | None = None) -> int:
        """Return the newest committed event id, or zero for an empty log."""

        if through_minute is None:
            row = self.store.connection.execute("SELECT MAX(event_id) AS latest FROM event_log").fetchone()
        else:
            row = self.store.connection.execute(
                "SELECT MAX(event_id) AS latest FROM event_log WHERE world_minute<=?", (through_minute,),
            ).fetchone()
        return int((row["latest"] if row is not None else 0) or 0)

    def events_by_ids(self, event_ids: list[int]) -> list[dict[str, Any]]:
        values = list(dict.fromkeys(int(value) for value in event_ids if int(value) > 0))
        if not values:
            return []
        placeholders = ",".join("?" for _ in values)
        rows = self.store.connection.execute(
            "SELECT event_id,event_type,actor_id,world_minute,data_json FROM event_log "
            f"WHERE event_id IN ({placeholders}) ORDER BY event_id",
            tuple(values),
        ).fetchall()
        return [
            {**json.loads(row["data_json"]), "event_id": row["event_id"], "event_type": row["event_type"], "actor_id": row["actor_id"], "world_minute": row["world_minute"]}
            for row in rows
        ]

    def timeline_events(self, *, after_event_id: int = 0, limit: int = 100, include_ticks: bool = False, latest: bool = False,
                        event_types: tuple[str, ...] | None = None, player_ids: tuple[str, ...] = (),
                        public_only: bool = False) -> list[dict[str, Any]]:
        event_filter = "" if include_ticks else " AND event_type <> 'world_minute.advanced'"
        parameters: list[Any] = [max(0, int(after_event_id))]
        if event_types is not None:
            scopes = []
            if event_types:
                scopes.append(f"event_type IN ({','.join('?' for _ in event_types)})")
                parameters.extend(event_types)
            if player_ids:
                scopes.append(
                    f"(actor_id IN ({','.join('?' for _ in player_ids)}) AND "
                    "event_type IN ('behavior.started','behavior.completed','behavior.failed','behavior.interrupted'))"
                )
                parameters.extend(player_ids)
            if not scopes:
                return []
            event_filter += " AND (" + " OR ".join(scopes) + ")"
        if public_only:
            scopes = [f"({PUBLIC_EVENT})"]
            for player in player_ids:
                clause, people = _personal_event_filter(player)
                scopes.append(clause)
                parameters.extend(people)
            event_filter += " AND (" + " OR ".join(scopes) + ")"
        order = "DESC" if latest else "ASC"
        rows = self.store.connection.execute(
            "SELECT event_id,event_type,actor_id,world_minute,data_json FROM event_log "
            f"WHERE event_id>?{event_filter} ORDER BY event_id {order} LIMIT ?",
            (*parameters, max(1, min(int(limit), 500))),
        ).fetchall()
        if latest:
            rows = list(reversed(rows))
        return [{**json.loads(row["data_json"]), "event_id": row["event_id"], "event_type": row["event_type"], "actor_id": row["actor_id"], "world_minute": row["world_minute"]} for row in rows]

    def growth_events(self, event_types: tuple[str, ...], *, after: int, start: int, end: int) -> Iterator[GrowthEvent]:
        rows = self.store.connection.execute(
            """SELECT event_id, event_type, actor_id, world_minute, data_json,
                      actor_id IN (SELECT id FROM agent_state) AS character_action
               FROM event_log WHERE event_id>? AND world_minute BETWEEN ? AND ?
                 AND event_type IN (SELECT value FROM json_each(?)) ORDER BY event_id""",
            (after, start, end, json.dumps(event_types)),
        )
        for row in rows:
            yield GrowthEvent(row["event_id"], row["event_type"], row["world_minute"], row["actor_id"],
                              bool(row["character_action"]), json.loads(row["data_json"]))

    def event_type_counts(self) -> dict[str, int]:
        rows = self.store.connection.execute("SELECT event_type,COUNT(*) AS count FROM event_log GROUP BY event_type").fetchall()
        return {str(row["event_type"]): int(row["count"]) for row in rows}

    def wake_candidates(self, after: int, event_types: list[str], actor_id: str | None) -> list[Any]:
        placeholders = ",".join("?" for _ in event_types)
        if actor_id is None:
            scope = f"({PUBLIC_EVENT} OR (event_type='story.beat.activated' AND {PUBLIC_PAYLOAD}))"
            args = [after, *event_types]
        else:
            scope = "actor_id=?"
            args = [after, *event_types, actor_id]
        return self.store.connection.execute(
            "SELECT event_id,event_type,actor_id,data_json FROM event_log "
            f"WHERE event_id>? AND event_type IN ({placeholders}) AND {scope} ORDER BY event_id", args,
        ).fetchall()

    def recent_event_types(self, minute: int, limit: int = 120) -> list[str]:
        """Find the latest visible receipt of each kind, newest receipt first."""

        # Seek to the next distinct key in the existing event_type index. A
        # backwards scan of the full log must visit every old minute tick to
        # find (or rule out) rare events such as a charter signing.
        rows = self.store.connection.execute(
            """WITH RECURSIVE kinds(kind) AS (
                   SELECT MIN(event_type) FROM event_log
                   UNION ALL
                   SELECT (SELECT MIN(event_type) FROM event_log WHERE event_type > kinds.kind)
                   FROM kinds WHERE kind IS NOT NULL
               )
               SELECT recent.event_type FROM kinds
               JOIN event_log AS recent ON recent.event_id = (
                   SELECT e.event_id FROM event_log AS e
                   WHERE e.event_type = kinds.kind AND e.world_minute <= ?
                   ORDER BY e.event_id DESC LIMIT 1
               )
               ORDER BY recent.event_id DESC LIMIT ?""",
            (minute, max(1, min(int(limit), 500))),
        )
        return [str(row["event_type"]) for row in rows]

    def behavior_outcome_evidence(self, actor_id: str, execution_id: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        """Find the outcome and resource changes for exactly one execution."""

        rows = self.store.connection.execute(
            "SELECT event_id,event_type,world_minute,data_json FROM event_log "
            "WHERE actor_id=? AND event_type IN "
            "('behavior.completed','behavior.failed','behavior.interrupted','resource.changed') "
            "AND json_extract(data_json,'$.execution_id')=? ORDER BY event_id",
            (actor_id, execution_id),
        )
        changes: list[dict[str, Any]] = []
        for row in rows:
            data = json.loads(row["data_json"])
            event = {**data, "event_id": row["event_id"], "event_type": row["event_type"], "world_minute": row["world_minute"]}
            if row["event_type"] == "resource.changed":
                if isinstance(data.get("before"), (int, float)) and isinstance(data.get("after"), (int, float)):
                    changes.append(event)
                continue
            if row["event_type"] != "behavior.interrupted" or data.get("hard"):
                return event, changes
        return None, []

    def matching_event_count(
        self,
        *,
        event_type: str,
        match: dict[str, Any] | None = None,
        distinct_by: list[str] | tuple[str, ...] | None = None,
        actor_id: str = "",
    ) -> int:
        """Count durable events matching flat payload fields.

        Progression contracts need the full event history rather than a recent
        window.  ``distinct_by`` is useful for verified stages: two events for
        the same stage count once, while two different stages count twice.
        ``actor_id`` scopes a personal contract to the player who owns it.
        Payload fields are restricted to identifiers before they are embedded
        in a SQLite JSON path.
        """

        def json_path(key: str) -> str:
            value = str(key)
            if not re.fullmatch(r"[A-Za-z0-9_]+", value):
                raise ValueError(f"event payload field must be a flat identifier: {value}")
            return f"$.{value}"

        clauses = ["event_type = ?"]
        where_parameters: list[Any] = [str(event_type)]
        if actor_id:
            clauses.append("actor_id = ?")
            where_parameters.append(str(actor_id))
        for key, value in (match or {}).items():
            clauses.append(f"CAST(COALESCE(json_extract(data_json, ?), '') AS TEXT) = ?")
            where_parameters.extend((json_path(str(key)), str(value)))
        fields = list(distinct_by or [])
        select_parameters: list[Any] = []
        if fields:
            expressions = []
            for key in fields:
                expressions.append(f"CAST(COALESCE(json_extract(data_json, ?), '') AS TEXT)")
                select_parameters.append(json_path(str(key)))
            aggregate = "COUNT(DISTINCT " + " || char(31) || ".join(expressions) + ")"
        else:
            aggregate = "COUNT(*)"
        row = self.store.connection.execute(
            f"SELECT {aggregate} AS count FROM event_log WHERE {' AND '.join(clauses)}",
            tuple(select_parameters + where_parameters),
        ).fetchone()
        return int(row["count"] if row else 0)

    def behavior_start_counts(self) -> dict[str, int]:
        rows = self.store.connection.execute(
            "SELECT json_extract(data_json,'$.behavior_id') AS behavior_id,COUNT(*) AS count "
            "FROM event_log WHERE event_type='behavior.started' "
            "AND json_extract(data_json,'$.behavior_id') IS NOT NULL GROUP BY behavior_id"
        ).fetchall()
        return {str(row["behavior_id"]): int(row["count"]) for row in rows}

    def recent_events_for_actor(self, actor_id: str, *, limit: int = 2) -> list[dict[str, Any]]:
        rows = self.store.connection.execute(
            "SELECT event_id,event_type,world_minute,data_json FROM event_log WHERE actor_id=? ORDER BY event_id DESC LIMIT ?",
            (actor_id, max(1, min(int(limit), 10))),
        ).fetchall()
        return [{**json.loads(row["data_json"]), "event_id": row["event_id"], "event_type": row["event_type"], "world_minute": row["world_minute"]} for row in rows]

    def recent_access_denials(self, actor_id: str, minute: int, *, limit: int = 3) -> list[dict[str, Any]]:
        rows = self.store.connection.execute(
            """
            SELECT event_id, world_minute, data_json FROM event_log
            WHERE actor_id=? AND event_type='behavior.denied' AND world_minute<=?
              AND json_extract(data_json,'$.behavior')!=''
              AND json_extract(data_json,'$.behavior_id')!=''
              AND json_extract(data_json,'$.target')!=''
              AND json_extract(data_json,'$.scope')!=''
            ORDER BY event_id DESC LIMIT ?
            """,
            (actor_id, minute, limit),
        ).fetchall()
        return [{**json.loads(row["data_json"]), "event_id": row["event_id"], "minute": row["world_minute"]} for row in rows]

    def recent_events_by_types(
        self, event_types: list[str] | tuple[str, ...], *, limit: int = 20, actor_id: str | None = None,
        location_id: str | None = None, action_ids: list[str | dict] | tuple[str | dict, ...] = (),
        since_minute: int | None = None, after_event_id: int | None = None, before_event_id: int | None = None,
        payload_fields: dict[str, str | int | float | bool] | None = None, oldest_first: bool = False,
        participant_id: str | None = None,
        through_minute: int | None = None, public_only: bool = False,
    ) -> list[dict[str, Any]]:
        """Read matching receipts in commit order or reverse commit order."""

        wanted = [str(item) for item in (event_types or []) if str(item)]
        if not wanted:
            return []
        clauses = [f"event_type IN ({','.join('?' for _ in wanted)})"]
        parameters: list[Any] = list(wanted)
        if since_minute is not None:
            clauses.append("world_minute>=?")
            parameters.append(since_minute)
        if through_minute is not None:
            clauses.append("world_minute<=?")
            parameters.append(through_minute)
        if public_only:
            clauses.append(PUBLIC_EVENT)
        if after_event_id is not None:
            clauses.append("event_id>?")
            parameters.append(after_event_id)
        if before_event_id is not None:
            clauses.append("event_id<?")
            parameters.append(before_event_id)
        if actor_id is not None:
            clauses.append("actor_id=?")
            parameters.append(actor_id)
        if participant_id is not None:
            clause, people = _personal_event_filter(participant_id)
            clauses.append(clause)
            parameters.extend(people)
        if location_id is not None:
            clauses.append("COALESCE(json_extract(data_json,'$.location_id'), json_extract(data_json,'$.outcome.actual.location'))=?")
            parameters.append(location_id)
        for key, value in (payload_fields or {}).items():
            if key == "location_id":
                clauses.append("COALESCE(json_extract(data_json,'$.location_id'), json_extract(data_json,'$.outcome.actual.location'))=?")
                parameters.append(value)
            else:
                path = f"$.{key}"
                if type(value) is bool:
                    clauses.append("json_type(data_json,?)=?")
                    parameters.extend((path, "true" if value else "false"))
                    continue
                if type(value) in (int, float):
                    clauses.append("json_type(data_json,?) IN ('integer','real')")
                    parameters.append(path)
                clauses.append("json_extract(data_json,?)=?")
                parameters.extend((path, value))
        if action_ids:
            filters = []
            for ref in action_ids:
                if isinstance(ref, str):
                    filters.append("json_extract(data_json,'$.action_id')=?")
                    parameters.append(ref)
                elif isinstance(ref, dict) and set(ref) == {"action", "kind"}:
                    filters.append("(json_extract(data_json,'$.action_id')=? AND json_extract(data_json,'$.parameters.kind')=?)")
                    parameters.extend((ref["action"], ref["kind"]))
                else:
                    raise ValueError("invalid receipt Action reference")
            clauses.append("(" + " OR ".join(filters) + ")")
        where = " AND ".join(clauses)
        rows = self.store.connection.execute(
            "SELECT event_id,event_type,actor_id,world_minute,data_json FROM event_log "
            f"WHERE {where} ORDER BY event_id {'ASC' if oldest_first else 'DESC'} LIMIT ?",
            (*parameters, max(1, min(int(limit), 200))),
        ).fetchall()
        return [{**json.loads(row["data_json"]), "event_id": row["event_id"], "event_type": row["event_type"], "actor_id": row["actor_id"], "world_minute": row["world_minute"]} for row in rows]

    def has_emergent_story_activation(self, source_event_id: int) -> bool:
        row = self.store.connection.execute(
            """SELECT 1 FROM event_log WHERE event_type='story.beat.activated'
               AND json_extract(data_json,'$.beat_id') GLOB 'emergent:*'
               AND json_extract(data_json,'$.source_event_id')=? LIMIT 1""",
            (int(source_event_id),),
        ).fetchone()
        return row is not None

    def latest_chapter_for_player(self, player_id: str) -> dict[str, Any] | None:
        row = self.store.connection.execute(
            """SELECT event_id,world_minute,data_json FROM event_log
               WHERE event_type='story.beat.activated' AND (
                   COALESCE(json_array_length(data_json,'$.audience'),0)=0
                   OR EXISTS (SELECT 1 FROM json_each(data_json,'$.audience') WHERE value IN (?, 'player'))
               ) ORDER BY event_id DESC LIMIT 1""", (player_id,),
        ).fetchone()
        if row is None:
            return None
        return {**json.loads(row["data_json"]), "event_id": row["event_id"], "world_minute": row["world_minute"]}

    def player_story_chapters(self, player_id: str, *, limit: int = 36) -> list[dict[str, Any]]:
        """Return recent story chapters visible to this player."""
        rows = self.store.connection.execute(
            """SELECT event_id,world_minute,data_json FROM event_log
               WHERE event_type='story.beat.activated'
               AND ((COALESCE(json_extract(data_json,'$.visibility'),'public')='public'
                     AND (COALESCE(json_array_length(data_json,'$.audience'),0)=0
                          OR json_extract(data_json,'$.public_summary')!=''))
                    OR EXISTS (SELECT 1 FROM json_each(data_json,'$.audience') WHERE value IN (?,'player')))
               ORDER BY event_id DESC LIMIT ?""",
            (player_id, limit),
        ).fetchall()
        chapters = [{**json.loads(row["data_json"]), "event_id": row["event_id"], "world_minute": row["world_minute"]}
                    for row in rows]
        visible = {chapter["event_id"] for chapter in chapters}
        return [{**chapter, "previous_chapter_id": chapter.get("previous_chapter_id")
                 if chapter.get("previous_chapter_id") in visible else None} for chapter in chapters]

    def recent_outcomes_for_actor(self, actor_id: str, *, limit: int = 5) -> list[dict[str, Any]]:
        """Return behavior outcomes even when later action events are numerous."""

        rows = self.store.connection.execute(
            "SELECT event_id,event_type,world_minute,data_json FROM event_log "
            "WHERE actor_id=? AND event_type IN ('behavior.completed','behavior.failed','behavior.interrupted') "
            "ORDER BY event_id DESC LIMIT ?",
            (actor_id, max(1, min(int(limit), 20))),
        ).fetchall()
        return [{**json.loads(row["data_json"]), "event_id": row["event_id"], "event_type": row["event_type"], "world_minute": row["world_minute"]} for row in rows]

    def recent_world_change_events(self, *, limit: int = 8, public_only: bool = False) -> list[dict[str, Any]]:
        """Return durable world proposal results for the God view."""

        visibility = f" AND ({PUBLIC_EVENT})" if public_only else ""
        rows = self.store.connection.execute(
            "SELECT event_id,event_type,actor_id,world_minute,data_json FROM event_log "
            "WHERE (event_type LIKE 'world.change.%' OR event_type IN ('entity.created','world.rule.followed'))"
            f"{visibility} ORDER BY event_id DESC LIMIT ?",
            (max(1, min(int(limit), 30)),),
        ).fetchall()
        return [{**json.loads(row["data_json"]), "event_id": row["event_id"], "event_type": row["event_type"], "actor_id": row["actor_id"], "world_minute": row["world_minute"]} for row in rows]

    def recent_behavior_outcomes(self, *, limit: int = 8, public_only: bool = False) -> list[dict[str, Any]]:
        return self.recent_events_by_types(("behavior.completed", "behavior.failed", "behavior.interrupted"),
                                           limit=max(1, min(int(limit), 30)), public_only=public_only)

    def behavior_history(self, actor_id: str, minute: int, *, window: int = 1440) -> dict[str, dict]:
        """Summarize an actor's own outcomes before limiting any display samples."""

        rows = self.store.connection.execute(
            """WITH outcomes AS (
                   SELECT json_extract(data_json, '$.behavior_id') AS behavior,
                          event_type, world_minute,
                          ROW_NUMBER() OVER (
                              PARTITION BY json_extract(data_json, '$.behavior_id')
                              ORDER BY world_minute DESC, event_id DESC
                          ) AS rank
                   FROM event_log
                   WHERE actor_id = ? AND world_minute <= ?
                     AND event_type IN ('behavior.completed','behavior.failed','behavior.interrupted')
               )
               SELECT behavior,
                      SUM(world_minute > ? AND event_type = 'behavior.completed') AS completed,
                      SUM(world_minute > ? AND event_type = 'behavior.failed') AS failed,
                      SUM(world_minute > ? AND event_type = 'behavior.interrupted') AS interrupted,
                      MAX(CASE WHEN rank = 1 THEN world_minute END) AS last_minute,
                      MAX(CASE WHEN rank = 1 THEN event_type END) AS last_type
               FROM outcomes WHERE behavior IS NOT NULL GROUP BY behavior""",
            (actor_id, minute, minute - window, minute - window, minute - window),
        ).fetchall()
        return {row["behavior"]: dict(row) for row in rows}

    @staticmethod
    def _resource_amount(entity: dict[str, Any]) -> float | None:
        state = entity.get("initial_state") if isinstance(entity.get("initial_state"), dict) else {}
        value = entity.get("amount", state.get("quantity", state.get("amount")))
        return float(value) if isinstance(value, (int, float)) else None

    def world_trends(self, *, current_minute: int | None = None) -> dict[str, Any]:
        """Build compact weekly/monthly aggregates for the world-level Agent.

        The God view needs evidence of change, not another unbounded event
        dump.  Aggregates are derived from the event log and current SQLite
        projections; no time-decay score is applied to character memory.
        """

        end = int(self.store.repositories.metadata.get("world_minute", 0) if current_minute is None else current_minute)
        baseline = self.store.repositories.metadata.get("resource_baseline", {}) or {}
        resources: list[dict[str, Any]] = []
        resource_labels: dict[str, str] = {}
        for item in self.store.repositories.entities.entities_of_type("resource"):
            try:
                entity = self.store.repositories.entities.get_entity(str(item["id"]))
            except KeyError:
                continue
            amount = self._resource_amount(entity)
            if amount is None:
                continue
            resource_labels[str(item["id"])] = str(entity.get("name", item["id"])).replace("_", " ")
            initial = baseline.get(str(item["id"]))
            row = {"name": str(entity.get("name", item["id"])).replace("_", " "), "current": round(amount, 3)}
            if isinstance(initial, (int, float)):
                row["change_from_start"] = round(amount - float(initial), 3)
            resources.append(row)

        def aggregate(window: int) -> dict[str, Any]:
            start = max(0, end - int(window))
            rows = self.store.connection.execute(
                "SELECT event_type,data_json FROM event_log WHERE world_minute>? AND world_minute<=?",
                (start, end),
            ).fetchall()
            resource_regenerated: dict[str, float] = {}
            resource_delta: dict[str, float] = {}
            relationship_delta: dict[str, float] = {}
            relationship_changes: dict[str, int] = {}
            goal_updates = 0
            goal_progress: dict[str, int] = {}
            behavior_completed = behavior_failed = 0
            signal_events: dict[str, int] = {}
            world_property_deltas: dict[str, float] = {}
            for row in rows:
                event_type = str(row["event_type"])
                data = json.loads(row["data_json"])
                if event_type == "resource.regenerated":
                    key = str(data.get("resource_id", "resource"))
                    resource_regenerated[key] = resource_regenerated.get(key, 0.0) + float(data.get("amount", 0) or 0)
                elif event_type == "resource.changed":
                    key = str(data.get("resource_id", "resource"))
                    resource_delta[key] = resource_delta.get(key, 0.0) + float(data.get("delta", 0) or 0)
                elif event_type == "relationship.changed":
                    relation = str(data.get("relation", "related"))
                    relationship_delta[relation] = relationship_delta.get(relation, 0.0) + float(data.get("delta", 0) or 0)
                    relationship_changes[relation] = relationship_changes.get(relation, 0) + 1
                elif event_type == "goal.updated":
                    goal_updates += 1
                elif event_type == "behavior.completed":
                    behavior_completed += 1
                    expected = ((data.get("outcome") or {}).get("expected") or {})
                    for tag in expected.get("goal_tags", []) or []:
                        goal_progress[str(tag)] = goal_progress.get(str(tag), 0) + 1
                elif event_type in {"behavior.failed", "behavior.interrupted"}:
                    behavior_failed += 1
                if data.get("trend") is True:
                    signal_events[event_type] = signal_events.get(event_type, 0) + 1
                if event_type == "world.property_changed":
                    property_id = str(data.get("property", "property"))
                    world_property_deltas[property_id] = world_property_deltas.get(property_id, 0.0) + float(data.get("delta", 0) or 0)
            current_relationships = self.store.repositories.entities.list_relationships()
            relation_current: dict[str, dict[str, float]] = {}
            for item in current_relationships:
                relation = str(item.get("type", "related"))
                value = float(item.get("relation_strength", item.get("trust", 0)) or 0)
                bucket = relation_current.setdefault(relation, {"total": 0.0, "count": 0.0})
                bucket["total"] += value
                bucket["count"] += 1
            relationships = []
            for relation, values in sorted(relation_current.items()):
                current_average = values["total"] / max(1.0, values["count"])
                delta = relationship_delta.get(relation, 0.0)
                changes = relationship_changes.get(relation, 0)
                if not changes and abs(delta) < 1e-9 and abs(current_average) < 1e-9:
                    continue
                relationships.append({
                    "relation": relation,
                    "current_average": round(current_average, 4),
                    "delta": round(delta, 4),
                    "changes": changes,
                })
            return {
                "window_minutes": int(window),
                "from_minute": start,
                "to_minute": end,
                "resources_regenerated": {key: round(value, 3) for key, value in sorted(resource_regenerated.items())},
                "resource_deltas": {key: round(value, 3) for key, value in sorted(resource_delta.items())},
                "relationship_trends": relationships,
                "goal_trends": {
                    "goal_updates": goal_updates,
                    "completed_behaviors": behavior_completed,
                    "failed_or_interrupted_behaviors": behavior_failed,
                    "progress_by_tag": dict(sorted(goal_progress.items())),
                },
                "signal_events": dict(sorted(signal_events.items())),
                "world_property_deltas": {key: round(value, 4) for key, value in sorted(world_property_deltas.items())},
            }

        calendar = (self.store.repositories.metadata.get("setting", {}) or {}).get("calendar", {}) if isinstance(self.store.repositories.metadata.get("setting", {}), dict) else {}
        week_minutes = max(1, int(calendar.get("minutes_per_week", calendar.get("minutes_per_day", 1440) * 7) or 10080))
        month_minutes = max(week_minutes, int(calendar.get("minutes_per_month", calendar.get("minutes_per_day", 1440) * 30) or 43200))
        agents = self.store.repositories.entities.list_agents()
        active_goals = [str(agent.get("ultimate_goal", "")).strip() for agent in agents if str(agent.get("ultimate_goal", "")).strip()]
        weekly = aggregate(week_minutes)
        monthly = aggregate(month_minutes)
        pending_proposals = len(self.store.repositories.evolution.list_world_proposals(status="pending_evaluation", limit=100))
        active_story_threads = sum(
            1 for key, value in (self.store.repositories.metadata.get("story_state", {}) or {}).items()
            if key != "emergent_beats" and isinstance(value, dict) and value.get("status") == "active"
        )
        completed = float(weekly["goal_trends"]["completed_behaviors"] or 0)
        failed = float(weekly["goal_trends"]["failed_or_interrupted_behaviors"] or 0)
        total = completed + failed
        failure_rate = failed / max(1.0, total)
        resource_volatility = sum(abs(float(value)) for value in weekly.get("resource_deltas", {}).values())
        baseline_total = sum(abs(float(value)) for value in (baseline or {}).values()) or 1.0
        uncertainty = min(1.0, 0.45 * min(1.0, pending_proposals / 6.0) + 0.35 * min(1.0, active_story_threads / 6.0) + 0.20 * failure_rate)
        disorder = min(1.0, 0.55 * failure_rate + 0.25 * min(1.0, resource_volatility / baseline_total) + 0.20 * min(1.0, pending_proposals / 6.0))
        coherence = max(0.0, min(1.0, (completed / max(1.0, total)) * 0.7 + (1.0 - failure_rate) * 0.3))
        novelty = min(1.0, (len(weekly.get("signal_events", {})) + len(weekly.get("resource_deltas", {})) + len(weekly.get("world_property_deltas", {}))) / 12.0)
        return {
            "as_of_minute": end,
            "current_resources": sorted(resources, key=lambda item: str(item.get("name", ""))),
            "resource_labels": resource_labels,
            "active_goal_count": len(active_goals),
            "weekly": weekly,
            "monthly": monthly,
            "world_signals": {
                "uncertainty": round(uncertainty, 4),
                "disorder": round(disorder, 4),
                "coherence": round(coherence, 4),
                "novelty": round(novelty, 4),
                "basis": "derived observation only; signals do not mutate world state",
            },
        }

