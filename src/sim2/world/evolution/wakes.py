from __future__ import annotations

import json
from typing import Any


class EventWakeScheduler:
    """Queue Agent consumers from declarative event evidence.

    The scheduler knows only consumer names, event types, thresholds, and
    task persistence.  It does not know what a consumer means or which world
    behavior produced an event.  Content packages can therefore define a
    long-running synthesis threshold without Platform branches.
    """

    def __init__(self, store: Any):
        self.store = store

    def _policy(self, consumer: str) -> dict[str, Any]:
        root = self.store.repositories.metadata.get("evolution", {}) or {}
        if isinstance(root, dict):
            root = root.get("evolution", root)
        policy = root.get("event_wake_policy", {}) if isinstance(root, dict) else {}
        if not isinstance(policy, dict):
            return {}
        consumers = policy.get("consumers", {})
        if isinstance(consumers, dict) and isinstance(consumers.get(str(consumer)), dict):
            return dict(consumers[str(consumer)])
        # A flat policy remains useful for small/custom packages while the
        # preferred form is ``consumers: {name: ...}``.
        return dict(policy)

    # Bounded memory of already-woken evidence keys per group.  A key older
    # than this window may wake the consumer again, which is the desired
    # behavior for a long-running world.
    _SEEN_KEY_LIMIT = 512

    def _evidence_rows(self, after: int, event_types: list[str], actor_id: str | None) -> list[Any]:
        placeholders = ",".join("?" for _ in event_types)
        parameters = [after, *event_types]
        actor_filter = ""
        if actor_id is not None:
            actor_filter = " AND actor_id=?"
            parameters.append(actor_id)
        return self.store.connection.execute(
            "SELECT event_id,event_type,actor_id,data_json FROM event_log "
            f"WHERE event_id>? AND event_type IN ({placeholders}){actor_filter} ORDER BY event_id",
            parameters,
        ).fetchall()

    def _novel_rows(
        self,
        group_state: dict[str, Any],
        event_types: list[str],
        distinct_by: list[str],
        last_event_id: int,
        actor_id: str | None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Return pending events whose evidence key has not woken this group.

        ``distinct_by`` names event fields (payload fields, or the ``actor_id``
        and ``event_type`` columns).  Two events with the same values are the
        same evidence, so only the first one counts toward ``minimum_events``.
        Unlike a time cooldown this never suppresses genuinely new evidence.
        """

        scanned = int(group_state.get("scanned_event_id", last_event_id) or last_event_id)
        seen = [str(item) for item in (group_state.get("seen_keys") or [])]
        pending = [item for item in (group_state.get("pending") or []) if isinstance(item, dict) and "key" in item]
        known = set(seen) | {str(item["key"]) for item in pending}
        for row in self._evidence_rows(scanned, event_types, actor_id):
            key = self._distinct_key(row, distinct_by)
            scanned = int(row["event_id"])
            if key in known:
                continue
            known.add(key)
            pending.append({
                "event_id": int(row["event_id"]),
                "event_type": str(row["event_type"]),
                "actor_id": row["actor_id"],
                "key": key,
            })
        pending = pending[-self._SEEN_KEY_LIMIT:]
        state = {
            "scanned_event_id": scanned,
            "seen_keys": seen[-self._SEEN_KEY_LIMIT:],
            "pending": pending,
        }
        return pending, state

    @staticmethod
    def _distinct_key(row: Any, distinct_by: list[str]) -> str:
        try:
            payload = json.loads(row["data_json"] or "{}")
        except (TypeError, ValueError):
            payload = {}
        values: list[str] = []
        for key in distinct_by:
            if key in {"event_type", "actor_id"}:
                value = row[key]
            else:
                value = payload.get(key) if isinstance(payload, dict) else None
            values.append("" if value is None else str(value))
        return json.dumps(values, ensure_ascii=False, separators=(",", ":"))

    def _retain_priority_event(self, task_id: str, source: dict, consumer: str, actor: str, group: dict, due: int) -> str:
        """Upgrade pending evidence, or reserve the next slot if the earlier turn already ran."""
        row = self.store.connection.execute(
            "SELECT status,data_json FROM evolution_task WHERE task_id=?", (task_id,),
        ).fetchone()
        if row and row["status"] in {"ready", "scheduled"}:
            data = json.loads(row["data_json"])
            evidence = [item for item in data.get("source_events", []) if item["event_id"] != source["event_id"]]
            data.update(source_events=[*evidence[-63:], source], source_event_id=source["event_id"])
            self.store.connection.execute("UPDATE evolution_task SET data_json=? WHERE task_id=?", (json.dumps(data), task_id))
            return task_id
        task_id = f"{consumer}:event_group:{group['id']}:{actor}:{source['event_id']}"
        self.store.repositories.evolution.put_evolution_task(
            task_id, consumer, actor, group.get("task_type") or f"event_group:{group['id']}", due, 0, status="scheduled",
            data={"event_group": group["id"], "source_events": [source], "source_event_id": source["event_id"],
                  "minimum_events": 1, "agent_contract": group.get("agent_contract", {})},
        )
        return task_id

    def queue(
        self,
        consumer: str,
        event_id: int,
        event_type: str,
        actor_id: str | None,
        minute: int,
        *,
        task_type: str | None = None,
        explicit: bool = False,
        policy_consumer: str | None = None,
    ) -> str | None:
        consumer = str(consumer or "").strip()
        if not consumer:
            return None
        policy_name = policy_consumer or consumer
        policy = self._policy(policy_name)
        resident = consumer in {"agent_decision", "agent_reflection"}
        actor_scoped = bool(policy.get("actor_scoped", resident and policy_name == consumer))
        if actor_scoped and not str(actor_id or "").strip():
            return None
        evidence_actor = str(actor_id) if actor_scoped else None
        task_actor = str(actor_id) if resident or actor_scoped else consumer
        scope = f":{task_actor}" if resident or actor_scoped else ""
        group_scope = scope if policy_name == consumer else f"{scope}:{policy_name}"
        configured_groups = [
            item for item in (policy.get("event_groups") or [])
            if isinstance(item, dict)
        ]
        groups = [
            item for item in configured_groups
            if isinstance(item, dict)
            and str(event_type) in {str(value) for value in (item.get("event_types") or [])}
        ]
        source = {"event_id": int(event_id), "event_type": str(event_type), "actor_id": actor_id}
        if groups:
            state_key = f"{consumer}:event_wake_group_state{group_scope}"
            states = dict(self.store.repositories.metadata.get(state_key, {}) or {})
            task_ids: list[str] = []
            for group in groups:
                group_id = str(group.get("id") or "group")
                group_state = states.get(group_id) or {}
                last_event_id = int(group_state.get("last_event_id", 0) or 0)
                cooldown_minutes = max(0, int(group.get("cooldown_minutes", 0) or 0))
                last_wake_minute = group_state.get("last_wake_minute")
                if cooldown_minutes and last_wake_minute is not None and int(minute) - int(last_wake_minute) < cooldown_minutes:
                    if event_type in group.get("priority_events", []) and event_id > last_event_id:
                        pending = f"{consumer}:event_group:{group_id}:{last_event_id}"
                        previous = group_state.get("task_id", pending)
                        due = last_wake_minute + cooldown_minutes
                        task = self._retain_priority_event(previous, source, consumer, task_actor, group, due)
                        states[group_id] = {**group_state, "task_id": task, "last_event_id": event_id,
                                            "last_wake_minute": due if task != previous else last_wake_minute}
                        self.store.repositories.metadata.set(state_key, states)
                        task_ids.append(task)
                    continue
                event_types = [str(value) for value in (group.get("event_types") or [])]
                if not event_types:
                    continue
                minimum = max(1, int(group.get("minimum_events", 1) or 1))
                distinct_by = [str(value) for value in (group.get("distinct_by") or []) if str(value)]
                new_state: dict[str, Any] = {}
                if distinct_by:
                    rows, new_state = self._novel_rows(group_state, event_types, distinct_by, last_event_id, evidence_actor)
                    if len(rows) < minimum:
                        # Keep the scan position and the novel evidence seen so
                        # far, so repeated events never re-enter the count.
                        states[group_id] = {**group_state, **new_state}
                        self.store.repositories.metadata.set(state_key, states)
                        continue
                    # The pending evidence wakes the consumer now; its keys
                    # are spent and must not count toward a later wake.
                    new_state = {
                        "scanned_event_id": new_state["scanned_event_id"],
                        "seen_keys": (new_state["seen_keys"] + [str(item["key"]) for item in rows])[-self._SEEN_KEY_LIMIT:],
                        "pending": [],
                    }
                else:
                    rows = self._evidence_rows(last_event_id, event_types, evidence_actor)
                    if len(rows) < minimum:
                        continue
                states[group_id] = {
                    **new_state,
                    "last_event_id": int(rows[-1]["event_id"]),
                    "observed_count": len(rows),
                    "minimum_events": minimum,
                    "cooldown_minutes": cooldown_minutes,
                    "last_wake_minute": int(minute),
                    "updated_minute": int(minute),
                }
                self.store.repositories.metadata.set(state_key, states)
                task_id = f"{consumer}:event_group:{group_id}:{int(rows[-1]['event_id'])}"
                self.store.repositories.evolution.put_evolution_task(
                    task_id,
                    consumer,
                    task_actor,
                    str(group.get("task_type") or f"event_group:{group_id}"),
                    int(minute),
                    0,
                    status="ready",
                    data={
                        "event_group": group_id,
                        "source_events": [
                            {"event_id": int(row["event_id"]), "event_type": str(row["event_type"]), "actor_id": row["actor_id"]}
                            for row in rows[-64:]
                        ],
                        "minimum_events": minimum,
                        "agent_contract": dict(group.get("agent_contract") or {}) if isinstance(group.get("agent_contract"), dict) else {},
                    },
                )
                task_ids.append(task_id)
            return task_ids[-1] if task_ids else None

        # Once a consumer declares evidence groups, an unmatched event is not
        # silently promoted to a direct wake.  That fallback made a one-character
        # configuration typo bypass thresholds and cooldowns.  Worlds can still
        # declare genuinely direct evidence or task channels explicitly.
        direct_events = {str(value) for value in (policy.get("direct_event_types") or [])}
        if configured_groups or direct_events:
            requested_task_type = str(task_type or f"event:{event_type}")
            direct_prefixes = [str(value) for value in (policy.get("direct_task_type_prefixes") or [])]
            if not explicit and str(event_type) not in direct_events and not any(
                requested_task_type.startswith(prefix) for prefix in direct_prefixes if prefix
            ):
                return None

        batch_minutes = int(policy.get("batch_minutes", 0) or 0)
        if batch_minutes <= 0:
            task_id = f"{consumer}:event:{int(event_id)}{scope}"
            self.store.repositories.evolution.put_evolution_task(
                task_id,
                consumer,
                task_actor,
                str(task_type or f"event:{event_type}"),
                int(minute),
                0,
                status="ready",
                data={"source_events": [source], "source_event_id": int(event_id), "source_event_type": str(event_type), "source_actor_id": actor_id},
            )
            return task_id

        batch_key = int(minute) // batch_minutes
        task_id = f"{consumer}:event_batch{group_scope}:{batch_key}"
        row = self.store.connection.execute(
            "SELECT status,data_json FROM evolution_task WHERE task_id=?", (task_id,)
        ).fetchone()
        if row is not None:
            if str(row["status"]) == "completed":
                return None
            data = json.loads(row["data_json"] or "{}")
            sources = list(data.get("source_events") or [])
            if not any(int(item.get("event_id", -1)) == int(event_id) for item in sources if isinstance(item, dict)):
                sources.append(source)
            data["source_events"] = sources[-64:]
            self.store.connection.execute(
                "UPDATE evolution_task SET data_json=? WHERE task_id=?",
                (json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")), task_id),
            )
            return task_id
        self.store.repositories.evolution.put_evolution_task(
            task_id,
            consumer,
            task_actor,
            str(task_type or f"event:{event_type}"),
            int(minute),
            0,
            status="ready",
            data={"source_events": [source], "batch_minutes": batch_minutes, "batch_key": batch_key},
        )
        return task_id
