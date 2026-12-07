from __future__ import annotations

import json
import os
from threading import RLock
from typing import Any, BinaryIO

from ..dsl.expressions import ExpressionSyntaxError, parse_expression, reference_paths
from ..world.evolution.agent_roles import role_enabled
from ..world.evolution.agent_roles import task_binding, workflow_key
from ..world.time import world_time_view
from .services import PlatformContext, PlatformService


class EvolutionService(PlatformService):
    """World signals and persisted evolution task lifecycle."""

    def __init__(self, context: PlatformContext) -> None:
        super().__init__(context)
        self._claim_lock = RLock()
        self._claim_file: BinaryIO | None = None
        self._owned_claims: set[str] = set()

    def _take_instance_lock(self) -> bool:
        """The kernel releases this ownership if its worker exits."""

        if self._claim_file is not None:
            return True
        path = self.store.db_path.resolve().with_suffix(".evolution.lock")
        handle = path.open("a+b")
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, PermissionError):
            handle.close()
            return False
        except BaseException:
            handle.close()
            raise
        self._claim_file = handle
        return True

    def _release_unused_lock(self) -> None:
        if not self._owned_claims and self._claim_file is not None:
            self._claim_file.close()
            self._claim_file = None

    def close(self) -> None:
        with self._claim_lock:
            self._owned_claims.clear()
            self._release_unused_lock()

    def world_trigger_context(self) -> dict[str, Any]:
        entities = self.store.repositories.entities
        amounts = entities.resource_amounts()
        properties, _ = entities.sync_world_properties_from_resources(amounts)
        return {**properties, **amounts}

    def recent_event_types(self, limit: int = 120) -> list[str]:
        return self.store.repositories.events.recent_event_types(self.store.repositories.metadata.world_minute(), limit)

    def emit_world_rule_signals(self, minute: int, *, agent_ids: set[str] | None = None) -> None:
        """Emit edge-triggered signals from active declarative world rules."""

        rules = self.rule_compiler.all_rules()
        if not rules:
            return
        world = self.world_trigger_context()
        signals = self.rule_compiler.signal_specs(agent={}, context={"recent_event_types": self.recent_event_types()}, world=world)
        state = dict(self.store.repositories.metadata.get("world_rule_signal_state", {}) or {})
        for signal in signals:
            name = str(signal.get("name") or "world_rule")
            state_key = str(signal.get("id") or name)
            was_active = bool(state.get(state_key, False))
            if not was_active:
                event_id = self._context.services["events"].append(
                    str(signal.get("event_type") or f"world.rule.{name}"),
                    None,
                    minute,
                    {
                        "rule": name,
                        "condition": signal.get("condition"),
                        "effect": signal.get("effect"),
                        "summary": str(signal.get("description") or name),
                        "signal": True,
                    },
                )
                for index, target in enumerate(signal.get("wake") or []):
                    target = str(target)
                    if target in (agent_ids if agent_ids is not None else {agent["id"] for agent in self.store.repositories.entities.list_agents()}):
                        role, actor_id = "agent_reflection", target
                    else:
                        role, actor_id = target, None
                    self._context.services["events"].queue_consumer(role, event_id, str(signal.get("event_type") or f"world.rule.{name}"), actor_id, minute, task_type=f"rule:{name}")
        active_ids = {str(item.get("id")) for item in signals}
        for rule in rules:
            state_key = str(rule.get("id") or rule.get("name") or "world_rule")
            state[state_key] = state_key in active_ids
        self.store.repositories.metadata.set("world_rule_signal_state", state)

    def emit_evolution_triggers(self, minute: int) -> None:
        evolution = self.store.repositories.metadata.get("evolution", {}) or {}
        config = evolution.get("evolution", evolution) if isinstance(evolution, dict) else {}
        triggers = config.get("triggers", []) if isinstance(config, dict) else []
        if not triggers:
            return
        states = dict(self.store.repositories.metadata.get("evolution_trigger_state", {}) or {})
        world = self.world_trigger_context()
        residents = None
        for trigger in triggers:
            trigger_id = str(trigger.get("id", ""))
            expression = str(trigger.get("when", ""))
            if not trigger_id or not expression:
                continue
            try:
                paths = set(reference_paths(parse_expression(expression)))
            except ExpressionSyntaxError:
                continue
            if any(path.startswith(("actor.", "agent.")) for path in paths):
                if residents is None:
                    residents = self.store.repositories.entities.list_agents()
                goal_scoped = any(path.startswith(("actor.goal.", "agent.goal.")) for path in paths)
                previous = states.get(trigger_id)
                previous = set(previous) if isinstance(previous, list) else set()
                active = set()
                for resident in residents:
                    goals = (
                        [item for item in (resident.get("goals") or []) if isinstance(item, dict) and item.get("id")]
                        if goal_scoped else [None]
                    )
                    for goal in goals:
                        actor_id = str(resident["id"])
                        scope = f"{actor_id}:{goal['id']}" if goal else actor_id
                        actor = {**resident, "goal": goal} if goal else resident
                        if self.conditions.evaluate(expression, agent=actor, world=world):
                            active.add(scope)
                            if scope not in previous:
                                self._queue_trigger(trigger, minute, actor_id=actor_id, goal=goal)
                states[trigger_id] = sorted(active)
            else:
                active = self.conditions.evaluate(expression, agent={}, world=world)
                if active and not states.get(trigger_id):
                    self._queue_trigger(trigger, minute)
                states[trigger_id] = active
        self.store.repositories.metadata.set("evolution_trigger_state", states)

    def _queue_trigger(
        self, trigger: dict[str, Any], minute: int, *, actor_id: str | None = None,
        goal: dict[str, Any] | None = None,
    ) -> None:
        trigger_id = str(trigger["id"])
        consumers = trigger.get("invoke") or []
        data = {"trigger_id": trigger_id, "condition": trigger["when"], "invoke": consumers}
        if goal:
            data.update(goal_id=goal["id"], summary=goal.get("statement"), goal_status=goal.get("status"))
        event_type = "evolution.triggered"
        event_id = self._context.services["events"].append(event_type, actor_id, minute, data)
        evolution = self.store.repositories.metadata.get("evolution", {}) or {}
        for index, target in enumerate(consumers):
            if binding := task_binding(evolution, str(target)):
                role, task_type = binding
                resolved_actor = actor_id
                if not resolved_actor and workflow_key(evolution, role) in {"agent_decision", "agent_reflection"}:
                    continue
            else:
                role, resolved_actor = self._context.services["api"].resolve_evolution_consumer(str(target), actor_id)
                workflow = workflow_key(evolution, role)
                if workflow in {"agent_decision", "agent_reflection"} and resolved_actor:
                    task_type = f"trigger:{trigger_id}"
                elif workflow in {"god", "story"}:
                    task_type = str(target)
                else:
                    continue
            self.uow.evolution.put_task(
                f"trigger:{trigger_id}:{event_id}:{index}", role, resolved_actor, task_type, minute, 0,
                data={"trigger_id": trigger_id, "source_event_id": event_id, "source_event_type": event_type},
            )

    def emit_due_evolution_tasks(self, minute: int) -> None:
        config = self.store.repositories.metadata.get("evolution", {}) or {}
        for task in self.uow.evolution.due_tasks(minute):
            if not role_enabled(config, task["role"]):
                continue
            self.uow.evolution.mark_ready(task["task_id"])
            self._context.services["events"].append(
                "evolution.task_due",
                task.get("actor_id"),
                minute,
                {"task_id": task["task_id"], "role": task["role"], "task_type": task["task_type"]},
            )

    def ready_evolution_tasks(self) -> list[dict[str, Any]]:
        """Return low-frequency Agent tasks without invoking an LLM."""

        config = self.store.repositories.metadata.get("evolution", {}) or {}
        return [task for task in self.uow.evolution.ready_tasks() if role_enabled(config, task["role"])]

    def claim_evolution_task(self, task_id: str) -> dict[str, Any] | None:
        with self._claim_lock:
            if not self._take_instance_lock():
                return None
            try:
                with self.store.transaction():
                    metadata = self.store.repositories.metadata
                    minute = int(metadata.get("world_minute", 0))
                    row = self.store.connection.execute("SELECT role FROM evolution_task WHERE task_id=?", (task_id,)).fetchone()
                    config = metadata.get("evolution", {}) or {}
                    if not row or not role_enabled(config, row["role"]):
                        return None
                    policy = (metadata.get("rules", {}) or {}).get("decision_policy") or {}
                    cap = policy.get("resident_sessions_per_day") if row["role"] in {"agent_decision", "agent_reflection"} else None
                    if cap:
                        day = world_time_view(self.store, minute)["day"]
                        usage = metadata.get("resident_model_usage", {}) or {}
                        used = int(usage.get("count", 0)) if usage.get("day") == day else 0
                        if used >= cap:
                            return None
                    claimed = self.uow.evolution.claim(task_id, minute)
                    if claimed and cap:
                        metadata.set("resident_model_usage", {"day": day, "count": used + 1})
                if claimed:
                    self._owned_claims.add(task_id)
                return claimed
            finally:
                self._release_unused_lock()

    def recover_claimed_evolution_tasks(self) -> list[str]:
        """Requeue due evolution work left behind by an interrupted process."""

        with self._claim_lock:
            if self._owned_claims:
                return []
            pending = self.store.connection.execute("SELECT 1 FROM evolution_task WHERE status='claimed' LIMIT 1").fetchone()
            if not pending or not self._take_instance_lock():
                return []
            try:
                with self.store.transaction():
                    minute = int(self.store.repositories.metadata.get("world_minute", 0))
                    task_ids = self.uow.evolution.recover_claimed(minute)
                    if task_ids:
                        self._context.services["events"].append(
                            "evolution.tasks_recovered", None, minute, {"task_ids": task_ids},
                        )
                    return task_ids
            finally:
                self._release_unused_lock()

    def _may_finish_claim(self, task_id: str) -> bool:
        row = self.store.connection.execute("SELECT status FROM evolution_task WHERE task_id=?", (task_id,)).fetchone()
        return row is not None and (row["status"] != "claimed" or task_id in self._owned_claims)

    def complete_evolution_task(self, task_id: str) -> None:
        with self._claim_lock:
            with self.store.transaction():
                if not self._may_finish_claim(task_id):
                    return
                minute = int(self.store.repositories.metadata.get("world_minute", 0))
                self.uow.evolution.complete(task_id, minute)
            self._owned_claims.discard(task_id)
            self._release_unused_lock()

    def retry_evolution_task(self, task_id: str, retry_minute: int, reason: str) -> None:
        """Return a failed low-frequency task to the scheduler with an audit event."""

        with self._claim_lock:
            with self.store.transaction():
                if not self._may_finish_claim(task_id):
                    return
                self._retry_claim(task_id, retry_minute, reason)
            self._owned_claims.discard(task_id)
            self._release_unused_lock()

    def _retry_claim(self, task_id: str, retry_minute: int, reason: str) -> None:
        minute = int(self.store.repositories.metadata.get("world_minute", 0))
        # A provider circuit breaker stops the runner before another request
        # can be issued, so a retry at the current minute cannot spin.  Keep
        # that boundary intact: advancing one world minute would make the
        # failed reflection/evolution turn observe a different world.  Other
        # rejections pass a future retry minute and retain their backoff.
        scheduled_minute = max(minute, int(retry_minute))
        with self.store.transaction():
            row = self.store.connection.execute(
                "SELECT role,actor_id,task_type,data_json FROM evolution_task WHERE task_id=?", (task_id,)
            ).fetchone()
            data: dict[str, Any] = {}
            task_meta: dict[str, Any] = {}
            if row is not None:
                task_meta = {
                    "role": str(row["role"] or ""),
                    "actor_id": row["actor_id"],
                    "task_type": str(row["task_type"] or ""),
                }
                try:
                    parsed = json.loads(row["data_json"] or "{}")
                    if isinstance(parsed, dict):
                        data = parsed
                except (TypeError, ValueError, json.JSONDecodeError):
                    data = {}
            data["retry_count"] = int(data.get("retry_count", 0) or 0) + 1
            data["last_retry_reason"] = str(reason)
            self.uow.evolution.reschedule(task_id, scheduled_minute, data)
            if scheduled_minute == minute:
                # ``step()`` normally promotes due tasks to ready. A provider
                # retry intentionally does not step, so promote this one now
                # and let the resumed runner claim it before time advances.
                self.uow.evolution.mark_ready(task_id)
            self._context.services["events"].append(
                "evolution.task_retry",
                None,
                minute,
                {
                    "task_id": task_id,
                    "retry_minute": scheduled_minute,
                    "reason": str(reason),
                    "retry_count": data["retry_count"],
                    **task_meta,
                },
            )
