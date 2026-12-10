from __future__ import annotations

import os
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from threading import RLock
from typing import TYPE_CHECKING, Any, BinaryIO
from uuid import uuid4

from ..dsl.expressions import ExpressionSyntaxError, parse_expression, reference_paths
from ..world.behavior.controllers import controller_mode
from ..world.evolution.agent_roles import (
    actor_workflow, execution_mode, growth_task, role_dispatch, role_enabled, role_task_runtime, task_binding,
    workflow_instance, workflow_key, workflow_profile, workflow_role,
)
from .context import recent_event_types, world_trigger_context
from .growth import growth_count, growth_outcome_event
from .time import world_time_view
from .residents import decision_blocker
from .service import PlatformService


@dataclass(frozen=True)
class EvolutionTurn:
    task_id: str
    task_type: str
    role: str
    actor_id: str
    workflow: str
    structural: bool
    max_per_pass: int | None
    max_iterations: int | None
    due_minute: int
    retry_count: int
    expires_minute: int | None


if TYPE_CHECKING:
    from .events import EventService
    from .memory.service import MemoryService
    from .rule_runtime import RuleConsumers, RuntimeRules
    from .scheduling import SchedulingService
    from .social import SocialService
    from .wake_service import WakeService


@dataclass(eq=False, repr=False)
class EvolutionService(PlatformService):
    """World signals and persisted evolution task lifecycle."""

    consumers: RuleConsumers
    events: EventService
    memory: MemoryService
    rules: RuntimeRules
    scheduling: SchedulingService
    social: SocialService
    wakes: WakeService

    def __post_init__(self) -> None:
        self._claim_lock = RLock()
        self._claim_file: BinaryIO | None = None
        self._owned_claims: dict[str, dict[str, Any]] = {}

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

    def emit_world_rule_signals(self, minute: int) -> None:
        """Emit edge-triggered signals from active declarative world rules."""

        rules = self.rules.rule_compiler.all_rules()
        if not rules:
            return
        world = world_trigger_context(self.store)
        signals = self.rules.rule_compiler.signal_specs(agent={}, context={"recent_event_types": recent_event_types(self.store)}, world=world)
        state = dict(self.store.repositories.metadata.get("world_rule_signal_state", {}) or {})
        for signal in signals:
            name = str(signal.get("name") or "world_rule")
            state_key = str(signal.get("id") or name)
            was_active = bool(state.get(state_key, False))
            if not was_active:
                event_id = self.events.append(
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
                for consumer in signal.get("wake") or []:
                    target = self.consumers.resolve_rule_consumer(consumer)
                    if target and list(target) != signal.get("registered_origin"):
                        self.wakes.queue(consumer, event_id, signal["event_type"], None, minute,
                                         task_type=f"rule:{name}", target=target)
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
        world = world_trigger_context(self.store)
        residents = None
        residents_with_goals = None
        for trigger in triggers:
            trigger_id = str(trigger.get("id", ""))
            expression = str(trigger.get("when", ""))
            if not trigger_id or not expression:
                continue
            try:
                paths = set(reference_paths(parse_expression(expression)))
            except ExpressionSyntaxError:
                continue
            actor_paths = {path for path in paths if path.startswith(("actor.", "agent."))}
            if actor_paths:
                goal_paths = {path for path in actor_paths if path.startswith(("actor.goal.", "agent.goal."))}
                # Indexed paths can resolve fields that are absent from the static references.
                if goal_paths == actor_paths and "[" not in expression:
                    if residents_with_goals is None:
                        residents_with_goals = self.store.repositories.entities.agents_with_goals()
                    population = residents_with_goals
                else:
                    if residents is None:
                        residents = self.store.repositories.entities.list_agents()
                    population = residents
                previous = states.get(trigger_id)
                previous = set(previous) if isinstance(previous, list) else set()
                active = set()
                for resident in population:
                    goals = (
                        [item for item in (resident.get("goals") or []) if isinstance(item, dict) and item.get("id")]
                        if goal_paths else [None]
                    )
                    for goal in goals:
                        actor_id = str(resident["id"])
                        scope = f"{actor_id}:{goal['id']}" if goal else actor_id
                        actor = {**resident, "goal": goal} if goal else resident
                        if self.rules.conditions.evaluate(expression, agent=actor, world=world):
                            active.add(scope)
                            if scope not in previous:
                                self._queue_trigger(trigger, minute, actor_id=actor_id, goal=goal)
                states[trigger_id] = sorted(active)
            else:
                active = self.rules.conditions.evaluate(expression, agent={}, world=world)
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
        event_id = self.events.append(event_type, actor_id, minute, data)
        evolution = self.store.repositories.metadata.get("evolution", {}) or {}
        for index, target in enumerate(consumers):
            if binding := task_binding(evolution, str(target)):
                role, task_type = binding
                resolved_actor = actor_id
                if not resolved_actor and execution_mode(evolution, role) == "actor":
                    continue
            else:
                role, resolved_actor = self.consumers.resolve_evolution_consumer(str(target), actor_id)
                if execution_mode(evolution, role) == "actor" and resolved_actor:
                    task_type = f"trigger:{trigger_id}"
                elif execution_mode(evolution, role) == "service":
                    task_type = str(target)
                else:
                    continue
            self.store.repositories.evolution.put_evolution_task(
                f"trigger:{trigger_id}:{event_id}:{index}", role, resolved_actor, task_type, minute, 0,
                data={"trigger_id": trigger_id, "source_event_id": event_id, "source_event_type": event_type},
            )

    def emit_due_evolution_tasks(self, minute: int) -> None:
        config = self.store.repositories.metadata.get("evolution", {}) or {}
        for task in self.store.repositories.evolution.due_evolution_tasks(minute):
            if not role_enabled(config, task["role"]):
                continue
            self.store.repositories.evolution.mark_evolution_task_ready(task["task_id"])
            self.events.append(
                "evolution.task_due",
                task.get("actor_id"),
                minute,
                {"task_id": task["task_id"], "role": task["role"], "task_type": task["task_type"]},
            )

    def ready_evolution_tasks(self, *, before_tick: bool | None = None) -> list[dict[str, Any]]:
        """Return low-frequency Agent tasks without invoking an LLM."""

        with self.store.read_transaction():
            config = self.store.repositories.metadata.get("evolution", {}) or {}
            return [task for task in self.store.repositories.evolution.ready_evolution_tasks() if role_enabled(config, task["role"])
                    and (before_tick is None or bool(role_dispatch(config, task["role"]).get("before_tick")) == before_tick)]

    def ready_evolution_task_ids(self, *, before_tick: bool | None = None) -> list[str]:
        ordered = sorted(self.ready_evolution_tasks(before_tick=before_tick), key=lambda task: (task["due_minute"], task["task_id"]))
        return [task["task_id"] for task in ordered]

    def prepare_evolution_turn(self, task_id: str) -> EvolutionTurn | None:
        repo = self.store.repositories
        with self.store.read_transaction():
            task = repo.evolution.get_task(task_id)
            if not task or task["status"] != "ready":
                return None
            config = self.evolution_config()
            _, profile = workflow_profile(config, task["role"])
            if not profile:
                return None
            role, actor_id = self.evolution_task_identity(task)
            if not actor_id:
                return None
            task_type = task["task_type"]
            workflow = workflow_key(config, task["role"])
            structural = role_task_runtime(config, task["role"], task_type).get("completion") == "structural"
            minute = repo.metadata.world_minute()
            policy = self.scheduling.decision_policy()
            structural_contract = self._growth_contract(config) if structural else {}
            obsolete = self._plan_work_obsolete(task, structural, structural_contract, minute)
            deferred = False
            actor_task = execution_mode(config, role) == "actor"
            if not obsolete and actor_task:
                obsolete, deferred = self._resident_work_state(task, actor_id, workflow, policy)
            if not obsolete and structural and structural_contract.get("behavior_constraints") and "player" in (structural_contract.get("assign_to") or []):
                deferred = sum(agent.get("role") == "player" for agent in repo.entities.list_agents()) != 1
        if obsolete:
            with self.store.transaction():
                current = repo.evolution.get_task(task_id)
                if current == task:
                    self.store.repositories.evolution.complete_evolution_task(task_id, repo.metadata.world_minute())
            return None
        if deferred:
            return None
        return EvolutionTurn(
            task_id, task_type, role, actor_id, workflow, structural, role_dispatch(config, role).get("max_per_pass"),
            policy.get("resident_session_iterations") if actor_task else None, task["due_minute"],
            int(task.get("retry_count", 0) or 0), (task.get("season_plan") or {}).get("expires_minute"),
        )

    @staticmethod
    def _growth_contract(config: dict) -> dict:
        binding = growth_task(config)
        root = config.get("evolution", config)
        return (root.get("contracts") or {}).get(binding["task"]) or {} if binding else {}

    def _plan_work_obsolete(self, task: dict, structural: bool, contract: dict, minute: int) -> bool:
        plan = task.get("season_plan") or {}
        if not plan and not (structural and task.get("event_group")):
            return False
        current = self.store.repositories.metadata.get("season_plan", {}) or {}
        if structural:
            action_id = current.get("behavior_action")
            if action_id and growth_count(self.store, "verb", behavior_action=action_id) > int(current.get("baseline", 0)):
                return True
            if task.get("event_group") and contract.get("behavior_constraints") and current.get("status") == "saturated":
                return True
        if not plan.get("plan_id"):
            return False
        if current.get("status") != "active" or current.get("plan_id") != plan["plan_id"]:
            return True
        return bool(task.get("use_review") and (minute >= current["expires_minute"] or growth_outcome_event(self.store, current)))

    def _resident_work_state(self, task: dict, actor_id: str, workflow: str, policy: dict) -> tuple[bool, bool]:
        repo = self.store.repositories
        try:
            resident = repo.entities.get_agent(actor_id)
        except KeyError:
            return True, False
        if controller_mode(resident) != "llm":
            return True, False
        task_type = task["task_type"]
        if workflow == "agent_reflection" and task_type == "daily_reflection":
            _, _, fresh = self.memory.daily_reflection_evidence(actor_id)
            return not fresh, False
        if workflow != "agent_decision":
            return False, False
        if task_type.startswith("behavior_assigned:"):
            if not any(item.get("source_event_id") == task.get("source_event_id") and item.get("status", "assigned") == "assigned"
                       for item in (resident.get("behavior_assignments") or []) if isinstance(item, dict)):
                return True, False
        condition = (policy.get("wake_while") or {}).get(task.get("source_event_type"))
        if condition and not self.rules.conditions.evaluate(condition, agent=resident, world=repo.metadata.world_properties()):
            return True, False
        return False, bool(decision_blocker(resident.get("initial_state") or {}))

    def claim_evolution_task(self, task_id: str) -> dict[str, Any] | None:
        with self._claim_lock:
            if not self._take_instance_lock():
                return None
            try:
                with self.store.transaction():
                    metadata = self.store.repositories.metadata
                    minute = int(metadata.get("world_minute", 0))
                    row = self.store.repositories.evolution.get_task(task_id)
                    config = metadata.get("evolution", {}) or {}
                    if not row or not role_enabled(config, row["role"]):
                        return None
                    policy = (metadata.get("rules", {}) or {}).get("decision_policy") or {}
                    cap = policy.get("resident_sessions_per_day") if execution_mode(config, row["role"]) == "actor" else None
                    if cap:
                        day = world_time_view(self.store, minute)["day"]
                        usage = metadata.get("resident_model_usage", {}) or {}
                        used = int(usage.get("count", 0)) if usage.get("day") == day else 0
                        if used >= cap:
                            return None
                    claimed = self.store.repositories.evolution.claim_evolution_task(task_id, minute)
                    if claimed and cap:
                        metadata.set("resident_model_usage", {"day": day, "count": used + 1})
                    if claimed:
                        claimed["claim_token"] = uuid4().hex
                        claimed["execution_role"], claimed["execution_actor_id"] = self.evolution_task_identity(claimed)
                if claimed:
                    self._owned_claims[task_id] = deepcopy(claimed)
                return claimed
            finally:
                self._release_unused_lock()

    def recover_claimed_evolution_tasks(self) -> list[str]:
        """Requeue due evolution work left behind by an interrupted process."""

        with self._claim_lock:
            if self._owned_claims:
                return []
            if not self.store.repositories.evolution.has_claimed_tasks() or not self._take_instance_lock():
                return []
            try:
                with self.store.transaction():
                    minute = int(self.store.repositories.metadata.get("world_minute", 0))
                    task_ids = self.store.repositories.evolution.recover_claimed_evolution_tasks(minute)
                    if task_ids:
                        self.events.append(
                            "evolution.tasks_recovered", None, minute, {"task_ids": task_ids},
                        )
                    return task_ids
            finally:
                self._release_unused_lock()

    def evolution_claim(self, task_id: str) -> dict[str, Any]:
        return deepcopy(self._owned_claims.get(task_id) or {})

    def evolution_config(self) -> dict[str, Any]:
        with self.store.read_transaction():
            return self.store.repositories.metadata.get("evolution", {}) or {}

    def evolution_contract_view(
        self, role: str, task_type: str, *, trigger_id: str | None = None, source_event_type: str = "",
    ) -> dict[str, Any] | None:
        """Resolve the declared contract and its current evidence for this role."""

        with self.store.read_transaction():
            config = self.evolution_config()
            root = config.get("evolution", config)
            contracts = root.get("contracts") or {}
            triggers = {item["id"]: item for item in root.get("triggers", []) or [] if isinstance(item, dict) and item.get("id")}
            spec = triggers.get(task_type.removeprefix("trigger:")) if task_type.startswith("trigger:") else None
            if task_type in contracts:
                spec = {"id": task_type, "contract": True, "agent_contract": contracts[task_type]}
            group = None
            if task_type.startswith("event_group:"):
                group_id = task_type.removeprefix("event_group:")
                consumers = (root.get("event_wake_policy") or {}).get("consumers") or {}
                policy = consumers.get(workflow_instance(config, role)) or {}
                group = next((item.get("agent_contract") for item in policy.get("event_groups", [])
                              if item.get("id") == group_id), None)
            contract = (spec or {}).get("agent_contract") or group
            explicit = triggers.get(trigger_id)
            if explicit:
                spec = explicit
                contract = {**(explicit.get("agent_contract") or {}), **(contract or {})}
            if contract is None:
                return None
            spec = spec or {}
            view = {
                "id": str(spec.get("id") or (task_type if group else "")),
                "condition": str(spec.get("when") or ("configured cadence contract" if spec.get("contract") else "configured evidence group")),
                **{key: value for key, value in contract.items() if key != "event_overrides"},
                **(contract.get("event_overrides") or {}).get(source_event_type, {}),
                **({"triggered": True} if explicit else {}),
            }
            if view.get("require_story_outcome"):
                view["narrative_role"] = workflow_role(config, "narrative")
            if view.get("evidence_sources"):
                view["observed_evidence"] = self.social.count_verified_evidence(view["evidence_sources"])
            return view

    def evolution_task_identity(self, task: dict[str, Any]) -> tuple[str, str | None]:
        role, actor_id = task["role"], task.get("actor_id")
        evolution = self.store.repositories.metadata.get("evolution", {}) or {}
        workflow = workflow_key(evolution, role)
        if execution_mode(evolution, role) == "service":
            registered = workflow_instance(evolution, role)
            return registered, actor_id or registered
        if actor_id and role == workflow:
            try:
                actor = self.store.repositories.entities.get_agent(actor_id)
            except KeyError:
                return role, None
            binding = "resident_turn" if workflow == "agent_decision" else "resident_review"
            role = actor_workflow(evolution, actor, binding)
        return role, actor_id

    def commit_evolution_intent(
        self, task_id: str, claim_token: str, submit: Callable[[], dict[str, Any]],
    ) -> dict[str, Any]:
        """Keep the claim and its evidence valid through the world mutation."""

        with self.store.transaction():
            claim = self._owned_claims.get(task_id)
            repo = self.store.repositories
            task = repo.evolution.get_task(task_id)
            stale = {"status": "rejected", "failed_check": "stale_evolution_task", "retryable": True,
                     "message": "The task or its evidence changed during the model turn."}
            if not claim or claim["claim_token"] != claim_token or not task or task["status"] != "claimed":
                return stale
            keys = ("role", "actor_id", "task_type", "occurrence", "source_event_id", "source_events")
            if any(claim.get(key) != task.get(key) for key in keys):
                return stale
            if not role_enabled(repo.metadata.get("evolution", {}) or {}, task["role"]):
                return stale
            if self.evolution_task_identity(task) != (claim["execution_role"], claim["execution_actor_id"]):
                return stale
            if source_id := task.get("source_event_id"):
                if not repo.events.events_by_ids([source_id]):
                    return stale
            if plan := claim.get("season_plan"):
                current = repo.metadata.get("season_plan", {}) or {}
                if (current.get("plan_id") != plan.get("plan_id") or current.get("status") != "active"
                        or repo.metadata.world_minute() >= int(current["expires_minute"])):
                    return stale
                plan_id = plan["plan_id"]
                if task_id == f"world-plan:growth:{plan_id}":
                    with repo.events.record_commission(plan_id, task_id):
                        return submit()
            return submit()

    def _may_finish_claim(self, task_id: str, claim_token: str | None) -> bool:
        status = self.store.repositories.evolution.task_status(task_id)
        if claim_token is not None:
            return bool(status == "claimed"
                        and self._owned_claims.get(task_id, {}).get("claim_token") == claim_token)
        return status is not None and (status != "claimed" or task_id in self._owned_claims)

    def _release_claim(self, task_id: str, claim_token: str | None) -> None:
        if claim_token is None or self._owned_claims.get(task_id, {}).get("claim_token") == claim_token:
            self._owned_claims.pop(task_id, None)
        self._release_unused_lock()

    def complete_evolution_task(self, task_id: str, *, claim_token: str | None = None) -> None:
        with self._claim_lock:
            try:
                with self.store.transaction():
                    if self._may_finish_claim(task_id, claim_token):
                        self.store.repositories.evolution.complete_evolution_task(task_id, self.store.repositories.metadata.world_minute())
            finally:
                self._release_claim(task_id, claim_token)

    def retry_evolution_task(self, task_id: str, retry_minute: int, reason: str, *, claim_token: str | None = None) -> None:
        """Return a failed low-frequency task to the scheduler with an audit event."""

        with self._claim_lock:
            try:
                with self.store.transaction():
                    if self._may_finish_claim(task_id, claim_token):
                        self._retry_claim(task_id, retry_minute, reason)
            finally:
                self._release_claim(task_id, claim_token)

    def _retry_claim(self, task_id: str, retry_minute: int, reason: str) -> None:
        minute = int(self.store.repositories.metadata.get("world_minute", 0))
        # A provider circuit breaker stops the runner before another request
        # can be issued, so a retry at the current minute cannot spin.  Keep
        # that boundary intact: advancing one world minute would make the
        # failed reflection/evolution turn observe a different world.  Other
        # rejections pass a future retry minute and retain their backoff.
        scheduled_minute = max(minute, int(retry_minute))
        with self.store.transaction():
            row = self.store.repositories.evolution.task_record(task_id)
            data = row["data"] if row else {}
            task_meta = {key: row[key] for key in ("role", "actor_id", "task_type")} if row else {}
            data["retry_count"] = int(data.get("retry_count", 0) or 0) + 1
            data["last_retry_reason"] = str(reason)
            self.store.repositories.evolution.reschedule_evolution_task(task_id, scheduled_minute, data)
            if scheduled_minute == minute:
                # ``step()`` normally promotes due tasks to ready. A provider
                # retry intentionally does not step, so promote this one now
                # and let the resumed runner claim it before time advances.
                self.store.repositories.evolution.mark_evolution_task_ready(task_id)
            self.events.append(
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
