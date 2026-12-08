from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .event_wakes import EventWakeScheduler
from ..world.evolution.agent_roles import execution_mode, role_enabled, wake_consumers, workflow_key, workflow_role
from ..world.visibility import visible_evidence


class WakeService:
    """Own all evolution-task creation from committed world events.

    The service is deliberately small: ``EventWakeScheduler`` computes the
    configured evidence threshold, while this class resolves consumers and
    persists the resulting task. Activity, social and world-definition code
    publish wakes here instead of writing evolution tasks directly.
    """

    def __init__(self, store: Any, resolve_consumer: Callable[[str, str | None], tuple[str, str | None]]):
        self.store = store
        self._resolve_consumer = resolve_consumer
        self.scheduler = EventWakeScheduler(self.store)

    def _validate_event(self, event_id: int, event_type: str) -> dict:
        """Reject wakes that do not point at a persisted source event."""

        rows = self.store.repositories.events.events_by_ids([int(event_id)])
        if not rows:
            raise ValueError(f"cannot wake a consumer from unknown event {event_id}")
        actual = str(rows[0].get("event_type") or "")
        if actual != str(event_type):
            raise ValueError(
                f"wake event type mismatch for {event_id}: expected {actual}, got {event_type}"
            )
        return rows[0]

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
        target: tuple[str, str] | None = None,
    ) -> str | None:
        evidence = self._validate_event(event_id, event_type)
        role, resolved_actor = target or self._resolve_consumer(str(consumer), actor_id)
        evolution = self.store.repositories.metadata.get("evolution", {}) or {}
        evolution = evolution.get("evolution", evolution) if isinstance(evolution, dict) else {}
        if not role_enabled(evolution, role):
            return None
        consumers = ((evolution.get("event_wake_policy", {}) or {}).get("consumers", {}) or {}) if isinstance(evolution, dict) else {}
        policy_name = str(consumer) if str(consumer) in consumers else role
        policy = consumers.get(policy_name, {}) or {}
        workflow = workflow_key(evolution, role)
        resident = execution_mode(evolution, role) == "actor"
        if resident and not resolved_actor:
            return None
        if visible_evidence(evidence, str(resolved_actor or "") if resident else role,
                            chapter_notice=workflow in {"structure", "narrative"}) is None:
            return None
        manual_events = {
            str(item)
            for item in (policy.get("manual_event_types") or [])
        }
        if not explicit and str(event_type) in manual_events:
            return None
        if resident and (
            target is not None
            or (explicit and (str(consumer) != role or str(task_type).startswith("behavior_assigned:")))
            or not policy
        ):
            task_id = f"{role}:event:{int(event_id)}:{resolved_actor}"
            self.store.repositories.evolution.put_evolution_task(
                task_id,
                role,
                resolved_actor,
                str(task_type or f"event:{event_type}"),
                int(minute),
                0,
                status="ready",
                data={
                    "source_events": [{"event_id": int(event_id), "event_type": str(event_type), "actor_id": actor_id}],
                    "source_event_id": int(event_id),
                    "source_event_type": str(event_type),
                    "source_actor_id": actor_id,
                },
            )
            return task_id
        return self.scheduler.queue(
            role,
            int(event_id),
            str(event_type),
            resolved_actor,
            int(minute),
            actor_role=resident,
            task_type=task_type,
            explicit=explicit,
            policy_consumer=policy_name,
        )

    def configured(self, event_id: int, event_type: str, actor_id: str | None, minute: int) -> None:
        """Publish one event to all consumers declared by the world package."""

        root = self.store.repositories.metadata.get("evolution", {}) or {}
        config = root.get("evolution", root) if isinstance(root, dict) else {}
        policy = config.get("event_wake_policy", {}) if isinstance(config, dict) else {}
        consumers = policy.get("consumers", {}) if isinstance(policy, dict) else {}
        if not isinstance(consumers, dict):
            return
        for role in consumers:
            self.queue(str(role), event_id, event_type, actor_id, minute, task_type=f"event:{event_type}")

    def followups(self, configured: dict[str, Any], event_id: int, event_type: str, actor_id: str | None, minute: int) -> None:
        """Publish explicitly declared event consumers from a definition."""

        for consumer in wake_consumers(configured):
            self.queue(
                consumer,
                event_id,
                event_type,
                actor_id,
                minute,
                task_type=f"event:{event_type}",
                explicit=True,
            )

    def story_source(self, event_id: int, event_type: str, actor_id: str | None, minute: int) -> str | None:
        """Create the configured narrative barrier for a validated source event."""

        self._validate_event(event_id, event_type)
        evolution = self.store.repositories.metadata.get("evolution", {}) or {}
        role = workflow_role(evolution, "narrative")
        if role is None:
            return None
        task_id = f"{role}:event:{int(event_id)}"
        self.store.repositories.evolution.put_evolution_task(
            task_id,
            role,
            role,
            f"narrative:{event_type}",
            int(minute),
            0,
            data={
                "source_event_id": int(event_id),
                "source_event_type": str(event_type),
                "source_actor_id": actor_id,
            },
        )
        return task_id
