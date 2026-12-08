"""Schedule resident controllers using the world's current behavior offers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..world.behavior.controllers import controller_mode
from ..world.evolution.agent_roles import actor_workflow
from ..world.intents.models import BehaviorIntent
from ..world.lifecycle import BUSY_STATUSES, is_inactive
from .service import PlatformService


@dataclass(frozen=True)
class ResidentTurn:
    actor_id: str
    controller: str
    role: str | None
    bt_fallback: bool
    can_act: bool


def decision_blocker(state: dict) -> str | None:
    if state.get("status") in BUSY_STATUSES:
        return "active_behavior"
    if is_inactive(state):
        return "incapacitated"
    return None


def background_parameters(behavior: dict[str, Any]) -> dict[str, Any] | None:
    """Supply available choices and let intent admission apply authored defaults."""

    parameters = {}
    for name, spec in (behavior.get("parameter_candidates") or {}).items():
        selected = next((option for option in spec.get("options") or () if option.get("available", True)), None)
        if selected is not None:
            parameters[name] = selected.get("value", selected.get("name"))
        elif spec["required"] and spec.get("default") is None:
            return None
    return parameters


if TYPE_CHECKING:
    from .behavior_intent import BehaviorIntentService
    from .scheduling import SchedulingService
    from .view.compiler import AgentViewCompiler


@dataclass(eq=False, repr=False)
class ResidentService(PlatformService):
    def turns(self) -> list[ResidentTurn]:
        with self.store.read_transaction():
            repo = self.store.repositories
            evolution = repo.metadata.get("evolution", {}) or {}
            turns = []
            for agent in repo.entities.list_agents():
                mode = controller_mode(agent)
                turns.append(ResidentTurn(
                    agent["id"], mode, actor_workflow(evolution, agent, "resident_turn") if mode == "llm" else None,
                    agent.get("controller_fallback") == "bt", decision_blocker(agent.get("initial_state") or {}) is None,
                ))
            return turns

    intent: BehaviorIntentService
    scheduling: SchedulingService
    view: AgentViewCompiler

    def decision_blocker(self, actor_id: str) -> str | None:
        try:
            actor = self.store.repositories.entities.get_agent(actor_id)
        except KeyError:
            return None
        return decision_blocker(actor.get("initial_state") or {})

    def has_active_behavior(self, actor_id: str) -> bool:
        state = self.store.repositories.entities.get_agent(actor_id).get("initial_state") or {}
        return bool(state.get("active_bt_instance") or state.get("active_action"))

    def latest_failure(self, actor_id: str) -> int | None:
        recent = self.store.repositories.events.recent_outcomes_for_actor(actor_id, limit=1)
        if recent and recent[0].get("event_type") == "behavior.failed":
            return int(recent[0].get("event_id", 0))
        return None

    def start_background_behavior(self, actor_id: str) -> dict | None:
        """Start the routine or choose among currently executable background behaviors."""

        repo = self.store.repositories
        with self.store.read_transaction():
            agent = repo.entities.get_agent(actor_id)
            if controller_mode(agent) == "manual" or decision_blocker(agent.get("initial_state") or {}):
                return None
            routine = agent.get("routine_bt_id")
            has_assignment = any(item.get("status", "assigned") == "assigned"
                                 for item in agent.get("behavior_assignments", []) or [] if isinstance(item, dict))
            view = self.view.build_decision_view(actor_id) if not routine or has_assignment else {}
            policy = self.scheduling.decision_policy() if view else {}
            option = self._background_option(agent, view, policy)
            if routine and option is None:
                ref, parameters = f"behavior:{routine}", {}
                reason = "Run the configured resident routine."
                configured_routine = True
            elif option is None:
                return None
            else:
                ref, parameters = option
                reason = "Configured background controller selected the highest-priority executable behavior."
                configured_routine = False
            minute = repo.metadata.world_minute()
        intent = BehaviorIntent(actor_id, ref, {}, parameters, reason, 1.0, f"bt:{actor_id}:{minute}:{ref}")
        return self.intent.submit_behavior(intent, configured_routine=configured_routine)

    @staticmethod
    def _background_option(agent: dict, view: dict, policy: dict) -> tuple[str, dict] | None:
        choices = [
            (item, parameters) for item in view.get("executable_behaviors") or []
            if item.get("ref") and (parameters := background_parameters(item)) is not None
        ]
        ranked = {item["ref"].removeprefix("behavior:"): (item, parameters) for item, parameters in choices}
        urgency = {str(item["id"]): float(item.get("urgency", 0) or 0)
                   for item in view.get("drives") or [] if isinstance(item, dict) and item.get("id")}
        limits = policy.get("assignment_urgency_limits", {"hydration": 0.6, "satiety": 0.6, "safety": 0.6})
        if all(urgency.get(need, 0) < limit for need, limit in limits.items()):
            for assignment in view.get("behavior_assignments") or []:
                if assigned := ranked.get(str(assignment.get("behavior_id"))):
                    return assigned[0]["ref"], assigned[1]
        if agent.get("routine_bt_id") or not choices:
            return None
        priority = [str(item) for item in agent.get("bt_priority", []) or []]
        scored = []
        for index, (item, parameters) in enumerate(choices):
            score = max((urgency.get(str(tag), 0.0) for tag in item.get("drive_tags") or []), default=0.0)
            identifier = item["ref"].removeprefix("behavior:")
            position = priority.index(identifier) if identifier in priority else len(priority)
            scored.append((score, -position, -index, item, parameters))
        selected = max(scored, key=lambda row: row[:3])[3:]
        if not any(score > policy.get("minimum_drive_score", 0.02) for score, *_ in scored):
            configured = next((ranked[item] for item in priority if item in ranked), None)
            # With no pressing need or authored priority, prefer work that stays in place.
            selected = configured or next((choice for choice in choices if "movement" not in (choice[0].get("goal_tags") or [])), selected)
        item, parameters = selected
        return item["ref"], parameters
