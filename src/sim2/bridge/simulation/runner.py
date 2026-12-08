from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import re
import unicodedata
from typing import Any, Callable, TYPE_CHECKING

from ..director import run_director_turn
from ...agents.session import AgentTurn
from ..agent import AgentBridge
from ...world.evolution.agent_roles import bind_workflow_providers, planning_role, runtime_provider_roles, workflow_key
from ...infra.models.gateway import LLMRouter
from ...platform.scheduling import InteractionReply

if TYPE_CHECKING:
    from ...platform.residents import ResidentTurn
    from ...platform.runtime import Platform
    from ...platform.scheduling import InteractionTurn


@dataclass
class SimulationReport:
    start_minute: int
    end_minute: int
    decisions: int = 0
    reflections: int = 0
    god_sessions: int = 0
    story_sessions: int = 0
    configured_sessions: dict[str, int] = field(default_factory=dict)
    waits: int = 0
    llm_errors: int = 0
    rejected_turns: int = 0
    interaction_replies_suppressed: int = 0
    interaction_threads_closed: int = 0
    event_types: dict[str, int] = field(default_factory=dict)
    selected_behaviors: dict[str, int] = field(default_factory=dict)
    degeneration_flags: list[str] = field(default_factory=list)
    diversity: dict[str, Any] = field(default_factory=dict)
    stop_reason: str | None = None
    bt_decisions: int = 0
    director_plans: int = 0
    director_errors: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "start_minute": self.start_minute,
            "end_minute": self.end_minute,
            "decisions": self.decisions,
            "reflections": self.reflections,
            "god_sessions": self.god_sessions,
            "story_sessions": self.story_sessions,
            "configured_sessions": self.configured_sessions,
            "waits": self.waits,
            "llm_errors": self.llm_errors,
            "rejected_turns": self.rejected_turns,
            "interaction_replies_suppressed": self.interaction_replies_suppressed,
            "interaction_threads_closed": self.interaction_threads_closed,
            "event_types": self.event_types,
            "selected_behaviors": self.selected_behaviors,
            "degeneration_flags": self.degeneration_flags,
            "diversity": self.diversity,
            "stop_reason": self.stop_reason,
            "bt_decisions": self.bt_decisions,
            "director_plans": self.director_plans,
            "director_errors": self.director_errors,
        }


class SimulationRunner:
    """Drive Platform minutes and invoke Agent phases only at boundaries."""

    def __init__(self, platform: Platform, providers: dict[str, Any], *, wait_cooldown_minutes: int = 30, llm_error_cooldown_minutes: int = 60, max_interaction_rounds: int | None = None, interaction_cooldown_minutes: int | None = None, interaction_thread_window_minutes: int | None = None, turn_observer: Callable[[AgentTurn, str], None] | None = None, resolve_interactions: bool = True):
        self.platform = platform
        self.resolve_interactions = bool(resolve_interactions)
        evolution = self.platform.evolution_config()
        interaction_policy = platform.scheduling.interaction_policy()
        self.wait_cooldown_minutes = max(1, int(wait_cooldown_minutes))
        self.llm_error_cooldown_minutes = max(1, int(llm_error_cooldown_minutes))
        evolution = evolution.get("evolution", evolution) if isinstance(evolution, dict) else {}
        self.providers = bind_workflow_providers(evolution, providers)
        limits = evolution.get("limits") if isinstance(evolution, dict) else {}
        self.continue_during_cooldown = bool((limits or {}).get("continue_during_cooldown"))
        director = evolution.get("director") if isinstance(evolution, dict) else {}
        self.director_cadence_minutes = max(1, int((director or {}).get("cadence_minutes", 60) or 60))
        self._last_director_plan_id = platform.current_plan_id()
        self.max_interaction_rounds = max(1, int(interaction_policy.get("max_rounds", 3) if max_interaction_rounds is None else max_interaction_rounds))
        self.interaction_cooldown_minutes = max(1, int(interaction_policy.get("reply_cooldown_minutes", 120) if interaction_cooldown_minutes is None else interaction_cooldown_minutes))
        self.interaction_thread_window_minutes = max(self.interaction_cooldown_minutes, int(interaction_policy.get("thread_window_minutes", 360) if interaction_thread_window_minutes is None else interaction_thread_window_minutes))
        self.decision_schedule = platform.scheduling.decision_schedule()
        self.interaction_schedule = platform.scheduling.interaction_schedule()
        self._event_decisions: dict[str, int] = {}
        self.turn_observer = turn_observer
        # Claims are transient.  Restore due work before this runner starts
        # scheduling new minutes so a crash cannot strand an evolution task.
        self.platform.recover_claimed_evolution_tasks()

    def _persist_scheduler_state(self) -> None:
        self.platform.scheduling.save_decision_schedule(self.decision_schedule)

    def _observe_turn(self, turn: AgentTurn, actor_id: str) -> None:
        if self.turn_observer is not None:
            self.turn_observer(turn, actor_id)

    def run(self, minutes: int, *, require_running: bool = True, until_actor_idle: str | None = None) -> SimulationReport:
        minutes = int(minutes)
        if minutes < 1:
            raise ValueError("minutes must be at least 1")
        self.platform.recover_claimed_evolution_tasks()
        start = self.platform.world_minute()
        report = SimulationReport(start, start + minutes)
        evolution = self.platform.evolution_config()
        director_provider = self.providers.get(planning_role(evolution))
        for offset in range(minutes):
            if require_running and self.platform.status().get("status") != "running":
                report.stop_reason = "runtime_not_running"
                break
            cooling_roles = self._blocking_provider_roles()
            if cooling_roles:
                report.stop_reason = "provider_cooldown:" + ",".join(cooling_roles)
                break
            # Resume and fully resolve any persisted zero-minute interaction
            # before advancing world time. This is the recovery path when a
            # provider cooldown paused a dialogue or trade halfway through.
            if not self._run_instant_interactions(report):
                cooling_roles = self._cooling_provider_roles()
                report.stop_reason = (
                    "provider_cooldown:" + ",".join(cooling_roles)
                    if cooling_roles else "interaction_pending"
                )
                break
            cooling_roles = self._blocking_provider_roles()
            if cooling_roles:
                report.stop_reason = "provider_cooldown:" + ",".join(cooling_roles)
                break
            if self.decision_schedule.provider_retry_pending:
                self.decision_schedule.provider_retry_pending = False
                self._run_due_evolution(report)
                self._run_idle_decisions(report)
                cooling_roles = self._blocking_provider_roles()
                if cooling_roles:
                    report.stop_reason = "provider_cooldown:" + ",".join(cooling_roles)
                    break
                self._persist_scheduler_state()
            early = self.platform.ready_evolution_task_ids(before_tick=True)
            if early:
                self._run_due_evolution(report, tasks=early)
                if require_running and self.platform.status().get("status") != "running":
                    break
            use_director_provider = director_provider is not None and not self._provider_cooling_down(director_provider)
            if use_director_provider and offset == 0:
                # Recover a boundary interrupted after the minute committed.
                self._plan_next_structure(report, director_provider, start)
            tick = self.platform.step()
            if use_director_provider:
                self._plan_next_structure(report, director_provider, tick["to_minute"])
            if not self._run_instant_interactions(report):
                cooling_roles = self._cooling_provider_roles()
                report.stop_reason = (
                    "provider_cooldown:" + ",".join(cooling_roles)
                    if cooling_roles else "interaction_pending"
                )
                break
            self._run_due_evolution(report)
            self._run_idle_decisions(report)
            if until_actor_idle and not self.platform.residents.has_active_behavior(until_actor_idle):
                break
        report.end_minute = self.platform.world_minute()
        summary = self.platform.scheduling.simulation_statistics()
        report.event_types = summary["event_types"]
        report.selected_behaviors = summary["behavior_starts"]
        report.diversity = {
            "unique_behaviors": len(report.selected_behaviors),
            "unique_event_types": len(report.event_types),
            "agents_with_distinct_locations": summary["locations"],
            "memories": summary["memories"],
            "relationships": summary["relationships"],
        }
        report.degeneration_flags = self._degeneration_flags(report, summary)
        self._persist_scheduler_state()
        return report

    def resolve_pending_interactions(self) -> SimulationReport:
        """Drain pending dialogue/trade micro-turns without advancing time."""

        minute = self.platform.world_minute()
        report = SimulationReport(minute, minute)
        resolved = self._run_instant_interactions(report)
        if not resolved:
            cooling_roles = self._cooling_provider_roles()
            report.stop_reason = (
                "provider_cooldown:" + ",".join(cooling_roles)
                if cooling_roles
                else "interaction_pending"
            )
        self._persist_scheduler_state()
        return report

    def _cooling_provider_roles(self) -> list[str]:
        return sorted(role for role, provider in self.providers.items() if self._provider_cooling_down(provider))

    def _blocking_provider_roles(self) -> list[str]:
        return [] if self.continue_during_cooldown else self._cooling_provider_roles()

    def provider_cooldown_seconds(self) -> float:
        """Longest cooldown left on any provider, for callers that wait it out."""

        return max((self._cooldown_seconds(provider) for provider in self.providers.values()), default=0.0)

    def _run_instant_interactions(self, report: SimulationReport) -> bool:
        """Drain pending interactions in event order with one consumer per instance."""

        queue = self.platform.scheduling
        if not queue.pending_interaction_ids(limit=1):
            return True
        evolution = self.platform.evolution_config()
        with queue.interaction_consumer() as acquired:
            if not acquired:
                return False
            self.interaction_schedule = queue.interaction_schedule()
            after = 0
            deferred_threads = set()
            while pending := queue.pending_interaction_ids(after=after):
                for event_id in pending:
                    after = event_id
                    task = queue.interaction_turn(event_id)
                    if task is None or task.thread in deferred_threads:
                        continue
                    outcome = self._dispatch_interaction(task, report)
                    if outcome == "quota":
                        deferred_threads.add(task.thread)
                    elif outcome == "retry":
                        return not any(workflow_key(evolution, role) == "agent_decision"
                                       for role in self.providers) and self.continue_during_cooldown
            return True

    def _dispatch_interaction(self, task: InteractionTurn, report: SimulationReport) -> str:
        queue = self.platform.scheduling
        minute = self.platform.world_minute()
        if not self.resolve_interactions or task.role is None:
            queue.finish_interaction(task.event_id, minute)
            return "handled"
        provider = self.providers.get(task.role)
        if provider is None or self._provider_cooling_down(provider):
            return "retry"

        kind, first, second = task.thread
        last_minute, rounds = self.interaction_schedule.rounds.get(task.thread, (minute, 0))
        if minute - last_minute >= self.interaction_thread_window_minutes:
            rounds = 0
        repeated = kind == "dialogue" and not task.player_message and self._is_repeated_message((first, second), minute, task.message)
        if repeated or rounds >= self.max_interaction_rounds:
            report.interaction_replies_suppressed += 1
            report.interaction_threads_closed += not repeated and rounds >= self.max_interaction_rounds
            queue.finish_interaction(task.event_id, minute)
            return "handled"
        if not self.platform.model_request_available("agent_decision", task.task_type):
            return "quota"
        completed = False
        reply_message = task.message if kind == "dialogue" else ""

        def commit_intent(submit: Callable[[], dict[str, Any]]) -> dict[str, Any]:
            nonlocal completed
            reply = InteractionReply(task.thread, rounds + 1, reply_message, minute + self.interaction_cooldown_minutes)
            result = queue.finish_interaction(task.event_id, minute, reply, submit=submit)
            if result.get("status") == "accepted":
                self.interaction_schedule = queue.interaction_schedule()
                completed = True
            return result

        turn = AgentBridge(self.platform, provider).run(
            role=task.role, actor_id=task.recipient_id, task_type=task.task_type, interaction=task.context,
            commit_intent=commit_intent,
        )
        self._observe_turn(turn, task.recipient_id)
        report.decisions += 1
        self._record_turn(report, turn.result, task.recipient_id)
        if completed:
            return "handled"
        if turn.result.get("failed_check") == "model_request_budget":
            return "quota"
        if turn.result.get("status") == "wait":
            report.waits += 1
            queue.finish_interaction(task.event_id, minute, InteractionReply(task.thread, rounds + 1, reply_message))
            self.interaction_schedule = queue.interaction_schedule()
            return "handled"
        return "retry"

    @staticmethod
    def _message_similarity(left: str, right: str) -> float:
        """Cheap language-independent overlap check for repeated replies."""

        def units(value: str) -> set[str]:
            text = unicodedata.normalize("NFKC", str(value or "")).casefold()
            text = re.sub(r"\s+", "", text)
            words = set(re.findall(r"[a-z0-9]+", text))
            cjk = "".join(re.findall(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]", text))
            words.update(cjk[index:index + 2] for index in range(max(0, len(cjk) - 1)))
            return words

        if not left or not right:
            return 0.0
        if unicodedata.normalize("NFKC", left).casefold() == unicodedata.normalize("NFKC", right).casefold():
            return 1.0
        a, b = units(left), units(right)
        return len(a & b) / max(1, len(a | b))

    def _is_repeated_message(self, pair: tuple[str, ...], minute: int, message: str) -> bool:
        if not message:
            return False
        recent = self.interaction_schedule.messages.get(tuple(pair), [])
        for previous_minute, previous in recent:
            if minute - previous_minute <= self.interaction_thread_window_minutes and self._message_similarity(message, previous) >= 0.72:
                return True
        return False

    def _run_idle_decisions(self, report: SimulationReport) -> None:
        policy = self.platform.scheduling.decision_policy()
        minute = self.platform.world_minute()
        self._refresh_decision_wakes(minute)
        for resident in self.platform.residents.turns():
            if resident.controller == "bt":
                self._run_bt_only_decision(resident, report, minute)
                continue
            if resident.role is None:
                continue
            actor_id = resident.actor_id
            provider = self.providers.get(resident.role)
            event_only = policy.get("resident_model_wakes_only")
            if event_only:
                project = (self.platform.project_view(resident.role, actor_id) or {}).get("project") or {}
                event_only = project.get("status") not in ("active", "blocked", "queued")
            if event_only or provider is None or self._provider_cooling_down(provider):
                if not policy.get("resident_requires_model") and resident.bt_fallback:
                    self._run_bt_only_decision(resident, report, minute)
                continue
            if self._event_decisions.get(actor_id) == minute or not resident.can_act:
                continue
            schedule = self.decision_schedule
            if minute < max(schedule.decision_not_before.get(actor_id, 0), schedule.llm_retry_until.get(actor_id, 0),
                            self.interaction_schedule.not_before.get(actor_id, 0)):
                continue
            failure = self.platform.residents.latest_failure(actor_id)
            if failure is not None and schedule.failure_seen.get(actor_id) != failure:
                schedule.failure_seen[actor_id] = failure
                schedule.decision_not_before[actor_id] = minute + 60
                continue
            task_type = "agent_plan_selection"
            if not self.platform.model_request_available("agent_decision", task_type):
                continue
            turn = AgentBridge(self.platform, provider, max_iterations=policy.get("resident_session_iterations")).run(
                role=resident.role, actor_id=actor_id, task_type=task_type,
            )
            self._observe_turn(turn, actor_id)
            report.decisions += 1
            self._record_turn(report, turn.result, actor_id)
            if self._provider_cooling_down(provider):
                if self.continue_during_cooldown:
                    continue
                return
            self._schedule_after_decision(actor_id, minute, turn, report)
            self._persist_scheduler_state()

    def _schedule_after_decision(self, agent_id: str, minute: int, turn: AgentTurn, report: SimulationReport) -> None:
        if turn.result.get("status") == "wait":
            report.waits += 1
            streak = self.decision_schedule.wait_streak.get(agent_id, 0) + 1
            self.decision_schedule.wait_streak[agent_id] = streak
            empty_catalog = not (turn.initial_context.get("executable_behaviors") or turn.initial_context.get("open_trade_offers"))
            delay = self.platform.scheduling.empty_catalog_delay(minute) if empty_catalog else self._wait_delay(streak)
            self.decision_schedule.decision_not_before[agent_id] = minute + delay
        elif turn.result.get("status") == "accepted":
            self.decision_schedule.llm_error_count.pop(agent_id, None)
            self.decision_schedule.wait_streak.pop(agent_id, None)
            if turn.result.get("interaction_committed") or turn.result.get("trade_committed") or any(key in turn.result for key in ("dialogue_id", "offer_id", "trade_status")):
                queue = self.platform.scheduling
                queue.set_interaction_cooldown(agent_id, minute + self.interaction_cooldown_minutes)
                self.interaction_schedule = queue.interaction_schedule()
            # If a selected BT fails at its first boundary, avoid an
            # unbounded same-minute retry loop while preserving prompt
            # driven replanning at the next safe boundary.
            self.decision_schedule.decision_not_before[agent_id] = minute + 1
        else:
            # A rejected turn has already consumed its bounded ReAct
            # budget. Let the world advance before trying again.
            self.decision_schedule.decision_not_before[agent_id] = minute + self.wait_cooldown_minutes

    def _run_bt_only_decision(self, resident: ResidentTurn, report: SimulationReport, minute: int) -> None:
        actor_id = resident.actor_id
        if not resident.can_act or minute < self.decision_schedule.decision_not_before.get(actor_id, 0):
            return
        result = self.platform.residents.start_background_behavior(actor_id)
        if result is None:
            self.decision_schedule.decision_not_before[actor_id] = minute + self.platform.scheduling.empty_catalog_delay(minute)
            return
        report.bt_decisions += 1
        self._record_turn(report, result, actor_id)
        self.decision_schedule.decision_not_before[actor_id] = minute + (1 if result.get("status") == "accepted" else self.wait_cooldown_minutes)
        self._persist_scheduler_state()

    def _wait_delay(self, streak: int) -> int:
        policy = self.platform.scheduling.decision_policy()
        values = policy.get("wait_backoff_minutes") or [self.wait_cooldown_minutes]
        delays = [max(1, int(value)) for value in values if isinstance(value, (int, float)) and int(value) > 0]
        if not delays:
            delays = [self.wait_cooldown_minutes]
        return delays[min(max(1, int(streak)) - 1, len(delays) - 1)]

    def _refresh_decision_wakes(self, minute: int) -> None:
        """Clear wait backoff for configured events without semantic branches."""

        self.decision_schedule.decision_event_cursor, actors = self.platform.scheduling.decision_wakes(self.decision_schedule.decision_event_cursor)
        for actor_id in actors:
            self.decision_schedule.decision_not_before[actor_id] = min(minute, self.decision_schedule.decision_not_before.get(actor_id, minute))
            self.decision_schedule.wait_streak.pop(actor_id, None)

    def _plan_next_structure(self, report: SimulationReport, provider: Any, minute: int) -> None:
        """Choose the next target from the committed minute's outcomes."""

        def observe(turn: AgentTurn, actor: str) -> None:
            self._record_turn(report, turn.result, actor)
            self._observe_turn(turn, actor)

        try:
            plan = run_director_turn(self.platform, provider, minute, observe=observe)
        except Exception:
            report.director_errors += 1
            plan = None
        if not isinstance(plan, dict):
            return
        plan_id = str(plan.get("plan_id") or "")
        if plan_id and plan_id != self._last_director_plan_id:
            self._last_director_plan_id = plan_id
            report.director_plans += 1

    def _run_due_evolution(self, report: SimulationReport, *, tasks: list[str] | None = None) -> None:
        claimed_by_role: Counter[str] = Counter()
        for task_id in self.platform.ready_evolution_task_ids() if tasks is None else tasks:
            task = self.platform.prepare_evolution_turn(task_id)
            if task is None:
                continue
            if task.max_per_pass is not None and claimed_by_role[task.role] >= task.max_per_pass:
                continue
            provider = self.providers.get(task.role)
            if provider is None:
                continue
            if self._provider_cooling_down(provider):
                if self.continue_during_cooldown:
                    continue
                return
            if not self.platform.model_request_available(task.workflow, task.task_type):
                continue
            claim = self.platform.claim_evolution_task(task_id)
            if claim is None:
                continue
            claimed_by_role[task.role] += 1
            token = claim["claim_token"]
            try:
                turn = AgentBridge(self.platform, provider, max_iterations=task.max_iterations).run(
                    role=task.role, actor_id=task.actor_id, task_type=task.task_type,
                    evolution_task_id=task_id, claim_token=token,
                )
            except Exception:
                self.platform.retry_evolution_task(task_id, task.due_minute, "agent session interrupted", claim_token=token)
                raise
            self._observe_turn(turn, task.actor_id)
            configured = task.workflow == "configured"
            if task.workflow == "structure":
                report.god_sessions += 1
            elif task.workflow == "narrative":
                report.story_sessions += 1
            elif task.workflow == "agent_decision":
                report.decisions += 1
                minute = self.platform.world_minute()
                self._refresh_decision_wakes(minute)
                self._event_decisions[task.actor_id] = minute
                if turn.result.get("status") in {"accepted", "wait"}:
                    self._schedule_after_decision(task.actor_id, minute, turn, report)
                    self._persist_scheduler_state()
            elif configured:
                report.configured_sessions[task.role] = report.configured_sessions.get(task.role, 0) + 1
            else:
                report.reflections += 1
            self._record_turn(report, turn.result, task.actor_id)
            if task.structural:
                completed = turn.result.get("task_status") == "completed"
            else:
                status = turn.result.get("status")
                completed = status in {"accepted", "wait"} or (configured and status == "skipped")
            cooling_down = self._provider_cooling_down(provider)
            if completed:
                self.platform.complete_evolution_task(task_id, claim_token=token)
            else:
                failed_check = str(turn.result.get("failed_check") or "")
                retry_delay = 0 if cooling_down else self._evolution_retry_delay(failed_check, task.retry_count, task.expires_minute)
                self.platform.retry_evolution_task(
                    task_id, self.platform.world_minute() + retry_delay,
                    str(turn.result.get("message") or failed_check or "evolution session rejected"), claim_token=token,
                )
            if cooling_down and not self.continue_during_cooldown:
                return

    def _evolution_retry_delay(self, failed_check: str, retry_count: int, expires_minute: int | None) -> int:
        """Schedule a retry within the original plan window when possible."""

        if failed_check == "llm_response":
            return self.llm_error_cooldown_minutes
        if failed_check == "budget_exhausted":
            base_delay = self.director_cadence_minutes if expires_minute is not None else 1440
        else:
            base_delay = 60
        delay = min(10080, base_delay * (2 ** min(retry_count, 6)))
        if expires_minute is not None:
            remaining = expires_minute - self.platform.world_minute()
            if remaining > 0:
                retry_floor = base_delay if failed_check == "budget_exhausted" and retry_count else 1
                delay = min(delay, max(retry_floor, remaining // 2))
        return delay

    @staticmethod
    def _cooldown_seconds(provider: Any) -> float:
        value = getattr(provider, "cooldown_remaining", 0.0)
        try:
            remaining = value() if callable(value) else value
            return max(0.0, float(remaining or 0.0))
        except (TypeError, ValueError):
            return 0.0

    @classmethod
    def _provider_cooling_down(cls, provider: Any) -> bool:
        """Avoid issuing more calls while a provider circuit breaker is open."""

        return cls._cooldown_seconds(provider) > 0.0

    def _record_turn(self, report: SimulationReport, result: dict[str, Any], actor_id: str) -> None:
        if result.get("status") != "rejected":
            return
        report.rejected_turns += 1
        if result.get("failed_check") != "llm_response":
            return
        report.llm_errors += 1
        if self._cooling_provider_roles():
            self.decision_schedule.provider_retry_pending = True
            return
        self._record_llm_failure(actor_id, self.platform.world_minute())

    def _record_llm_failure(self, actor_id: str, minute: int) -> None:
        count = self.decision_schedule.llm_error_count.get(actor_id, 0) + 1
        self.decision_schedule.llm_error_count[actor_id] = count
        delay = min(1440, self.llm_error_cooldown_minutes * (2 ** min(count - 1, 4)))
        self.decision_schedule.llm_retry_until[actor_id] = minute + delay

    def _degeneration_flags(self, report: SimulationReport, summary: dict[str, Any]) -> list[str]:
        flags: list[str] = []
        if report.decisions and not report.selected_behaviors:
            flags.append("decisions_without_any_behavior_execution")
        if report.decisions >= 10 and len(report.selected_behaviors) == 1:
            flags.append("single_behavior_dominance")
        if report.decisions > max(20, summary["agents"] * 20) and len(report.selected_behaviors) < max(2, summary["agents"] // 2):
            flags.append("excessive_replanning_or_low_execution")
        if report.event_types.get("trade.completed", 0) < 0:
            flags.append("invalid_trade_count")
        flags.extend(f"vital_depleted:{actor_id}" for actor_id in summary["depleted_vitals"])
        return flags


def run_simulation(
    platform: Platform,
    minutes: int,
    *,
    providers: dict[str, Any] | None = None,
    provider_name: str | None = None,
    provider_model: str | None = None,
    provider_max_completion_tokens: int | None = None,
    wait_cooldown_minutes: int = 30,
    llm_error_cooldown_minutes: int = 60,
    turn_observer: Callable[[AgentTurn, str], None] | None = None,
) -> SimulationReport:
    """Compose the configured model providers and advance the simulation."""

    if providers is None:
        evolution = platform.evolution_config()
        roles = runtime_provider_roles(evolution)
        providers = {}
        if roles:
            router = LLMRouter.from_default_config()
            providers = {
                role: router.new_provider_for_name(
                    provider_name, provider_model, max_completion_tokens=provider_max_completion_tokens, role=role,
                ) if provider_name else router.provider_for_role(role)
                for role in roles
            }
    return SimulationRunner(
        platform, providers, wait_cooldown_minutes=wait_cooldown_minutes,
        llm_error_cooldown_minutes=llm_error_cooldown_minutes, turn_observer=turn_observer,
    ).run(minutes)
