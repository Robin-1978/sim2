from __future__ import annotations

from dataclasses import dataclass

from typing import TYPE_CHECKING, Any

from ..world.evolution.agent_roles import project_profiles, role_task_id, role_wake_targets
from ..world.evolution.project import BEHAVIOR_RECEIPT
from .memory.receipts import receipt_fields, receipt_recipients, receipt_summary
from .service import PlatformService


if TYPE_CHECKING:
    from ..infra.storage.uow import UnitOfWork
    from .projects import ProjectService
    from .wake_service import WakeService


@dataclass(eq=False, repr=False)
class EventService(PlatformService):
    """The single runtime owner for committed world-event creation.

    The UnitOfWork still owns the SQLite transaction and the typed repository
    still performs the insert.  Platform services call this boundary instead
    of reaching into the repository directly, so event metadata and future
    publication rules have one place to evolve.
    """

    projects: ProjectService
    uow: UnitOfWork
    wakes: WakeService

    def behavior_outcome_evidence(self, actor_id: str, execution_id: str) -> tuple[dict | None, list[dict]]:
        with self.store.read_transaction():
            return self.store.repositories.events.behavior_outcome_evidence(actor_id, execution_id)

    def append(
        self,
        event_type: str,
        actor_id: str | None,
        minute: int,
        payload: dict[str, Any] | None = None,
        *,
        causation_id: str | None = None,
        correlation_id: str | None = None,
        project_evidence: bool = True,
    ) -> int:
        data = dict(payload or {})
        if causation_id is not None:
            data["causation_id"] = str(causation_id)
        if correlation_id is not None:
            data["correlation_id"] = str(correlation_id)
        if str(event_type).startswith("role.result."):
            raise ValueError("role.result events are issued by the configured role service")
        return self._append_and_dispatch_roles(str(event_type), actor_id, int(minute), data, project_evidence=project_evidence)

    def append_role_result(self, event_type: str, role: str, minute: int, data: dict[str, Any]) -> int:
        event_id = self._append_and_dispatch_roles(event_type, role, minute, data)
        self.wake(event_id, event_type, role, minute, wake="configured")
        return event_id

    def _append_and_dispatch_roles(self, event_type: str, actor_id: str | None, minute: int, data: dict[str, Any],
                                   *, project_evidence: bool = True) -> int:
        evolution = self.store.repositories.metadata.get("evolution", {}) or {}
        targets = role_wake_targets(evolution, event_type, data)
        projects = {} if event_type == BEHAVIOR_RECEIPT or not project_evidence else {
            role: profile for role, profile in project_profiles(evolution).items() if event_type in profile["receipts"]
        }
        if not targets and not projects:
            return self.uow.events.append(event_type, actor_id, minute, data)
        with self.store.transaction():
            event_id = self.uow.events.append(event_type, actor_id, minute, data)
            if projects:
                self.projects.observe(event_type, actor_id, minute, event_id, data, projects)
            for role, task in targets:
                self.uow.evolution.put_task(
                    role_task_id(role, task, event_id), role, role, task, minute, 0, status="ready",
                    data={"source_event_id": event_id, "source_event_type": event_type},
                )
        return event_id

    def publish(
        self,
        event_type: str,
        actor_id: str | None,
        minute: int,
        payload: dict[str, Any] | None = None,
        *,
        wake: str | dict[str, Any] | list[str] | tuple[Any, ...] | None = None,
        causation_id: str | None = None,
        correlation_id: str | None = None,
    ) -> int:
        """Append one fact and dispatch its declared wake in the same UoW.

        ``wake`` is deliberately a small publication vocabulary.  It carries
        no world meaning: ``configured`` uses the world wake policy,
        ``story_source`` creates the Story evidence barrier, and a mapping
        with ``wake`` delegates to explicitly declared follow-up consumers.
        """

        repo = self.store.repositories
        rules = repo.metadata.config_fields("rules", "memory_receipts")
        policy = (rules.get("memory_receipts") or {}).get(event_type)
        if policy is None:
            event_id = self.append(event_type, actor_id, minute, payload,
                                   causation_id=causation_id, correlation_id=correlation_id)
            if wake is not None:
                self.wake(event_id, event_type, actor_id, minute, wake=wake)
            return event_id

        data = dict(payload or {})
        receipt = {**data, "actor_id": actor_id}
        people = receipt_recipients(receipt, policy)
        data["observed_by"] = people
        with self.store.transaction():
            event_id = self.append(event_type, actor_id, minute, data,
                                   causation_id=causation_id, correlation_id=correlation_id)
            summary = receipt_summary(receipt)
            if summary:
                facts = receipt_fields(receipt, policy.get("fields", []))
                for person in people:
                    try:
                        agent = repo.entities.get_agent(person)
                    except KeyError:
                        continue
                    if agent.get("role") == "player":
                        continue
                    repo.memory.put_memory(person, "receipt", {
                        **facts, "summary": summary, "world_minute": minute,
                        "source_event_id": event_id, "source_event_type": event_type,
                        "source_type": "platform_receipt", "claim_status": policy.get("status", "observed"),
                        "participants": people, "importance": 0.82,
                    }, tier="long_term")
            if wake is not None:
                self.wake(event_id, event_type, actor_id, minute, wake=wake)
        return event_id

    def wake(
        self,
        event_id: int,
        event_type: str,
        actor_id: str | None,
        minute: int,
        *,
        wake: str | dict[str, Any] | list[str] | tuple[Any, ...],
    ) -> None:
        """Dispatch wake instructions for an already committed event."""

        if wake == "configured":
            self.wakes.configured(event_id, event_type, actor_id, int(minute))
            return
        if wake == "story_source":
            self.wakes.story_source(event_id, event_type, actor_id, int(minute))
            return
        if isinstance(wake, dict) and wake.get("configured"):
            self.wakes.configured(event_id, event_type, actor_id, int(minute))
        if isinstance(wake, dict) and wake.get("followups") is not None:
            followups = wake["followups"]
            if isinstance(followups, dict):
                self.wakes.followups(followups, event_id, event_type, actor_id, int(minute))
            else:
                self.wakes.followups({"wake": followups}, event_id, event_type, actor_id, int(minute))
            return
        if isinstance(wake, dict):
            self.wakes.followups(wake, event_id, event_type, actor_id, int(minute))
            return
        if isinstance(wake, (list, tuple)):
            self.wakes.followups({"wake": list(wake)}, event_id, event_type, actor_id, int(minute))
            return
        raise ValueError(f"unsupported wake publication: {wake!r}")

    def queue_consumer(
        self,
        consumer: str,
        event_id: int,
        event_type: str,
        actor_id: str | None,
        minute: int,
        *,
        task_type: str | None = None,
        explicit: bool = False,
    ) -> str | None:
        """Queue one configured consumer for an already recorded event."""

        return self.wakes.queue(
            str(consumer),
            int(event_id),
            str(event_type),
            actor_id,
            int(minute),
            task_type=task_type,
            explicit=explicit,
        )

