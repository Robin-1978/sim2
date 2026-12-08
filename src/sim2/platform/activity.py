from __future__ import annotations

from dataclasses import dataclass

import copy
import logging
from collections import Counter
from typing import TYPE_CHECKING, Any

from .action_pacing import SOCIAL_OUTCOME_DELIVERED, generated_action_unavailable
from ..dsl.expressions import ExpressionSyntaxError, parse_expression, reference_paths
from .context import execution_condition_context, entity_for_context, recent_event_types, world_trigger_context, calendar_context, configured_context_values, conflict_context
from ..world.definition_compiler import condition_syntax_error
from ..world.evolution.agent_roles import has_narrative_wake, wake_consumers
from .execution_recipes import execution_recipe, pin_execution_recipe
from ..world.lifecycle import clear_active_action
from ..world.stock_location import stock_location_error
from .service import PlatformService

_LOGGER = logging.getLogger("sim2.activity")


if TYPE_CHECKING:
    from .action_effects import ActionEffects
    from .action_information import ActionInformation
    from .behavior_service import BehaviorExecutionService
    from .events import EventService
    from .projects import ProjectService
    from .resources import ResourceLedger
    from .rule_runtime import RuntimeRules
    from .social import SocialService
    from .story_runtime import StoryService
    from .targets import TargetResolver


class _ActionRejected(Exception):
    """Roll back an Action whose reservation or outcome failed validation."""


@dataclass(eq=False, repr=False)
class ActivityService(PlatformService):
    """Long-running BT and Action execution service."""

    action_effects: ActionEffects
    action_information: ActionInformation
    events: EventService
    execution: BehaviorExecutionService
    projects: ProjectService
    resources: ResourceLedger
    rules: RuntimeRules
    social: SocialService
    story: StoryService
    targets: TargetResolver

    def _action_definition(self, action_info: dict[str, Any]) -> dict[str, Any] | None:
        if "definition_snapshot" in action_info:
            return action_info["definition_snapshot"]
        return self.store.repositories.entities.action_definition(action_info.get("action_id"))

    def _behavior_definition(self, bt_data: dict[str, Any], behavior_id: str) -> dict[str, Any]:
        if "behavior_snapshot" in bt_data:
            return bt_data["behavior_snapshot"]
        return self.store.repositories.entities.behavior_definition(behavior_id) or {}

    def _start_action(
        self, agent: dict[str, Any], execution_id: str, action_info: dict[str, Any], bt_data: dict[str, Any], minute: int,
    ) -> tuple[bool, str]:
        action_id = action_info.get("action_id")
        action = self._action_definition(action_info)
        if not action:
            return False, f"action is not registered: {action_id}"
        if reason := generated_action_unavailable(self.store, action, agent, minute):
            return False, reason
        state = dict(agent.get("initial_state") or {})
        parameters = self.execution.resolve_activity_parameters(dict(action_info.get("parameters") or {}), state)
        parameters = self.execution.apply_action_parameter_defaults(agent, action, parameters)
        action = pin_execution_recipe(self.store, action, parameters, bt_data)
        already_at_destination = bool(
            action.get("requires_destination")
            and action.get("completion", {}).get("if_already_at_destination")
            and parameters.get("location_id") == state.get("location_id")
        )
        resolved_target, target_error = self.targets.resolve(agent, parameters)
        if target_error:
            return False, target_error
        if resolved_target:
            for key in self.targets.TARGET_KEYS:
                if parameters.get(key):
                    parameters[key] = resolved_target["id"]
        condition_context = execution_condition_context(self.store, self.targets.canonical_id, agent, action, parameters, resolved_target, minute)
        condition_target = {**parameters, **(resolved_target or {})}
        world = self.store.repositories.metadata.get("world_properties", {}) or {}
        denial = self.rules.rule_compiler.denial(
            action=action,
            agent=agent,
            target=condition_target,
            context=condition_context,
            world=world,
        )
        if denial:
            return False, denial["message"]
        for predicate in action.get("preconditions", []) or []:
            if not self.rules.conditions.evaluate(str(predicate), agent=agent, target=condition_target, context=condition_context, world=world):
                return False, f"precondition failed: {predicate}"
        location_reason = stock_location_error(action, parameters, str(state.get("location_id") or ""), self.store.repositories, self.targets)
        if location_reason:
            return False, location_reason
        duration = self.execution.action_duration(agent, action, parameters, state.get("location_id"))
        if already_at_destination:
            behavior = self._behavior_definition(bt_data, str(state.get("active_behavior_id") or ""))
            if "no_op_travel_minutes" in behavior:
                duration = max(0, int(behavior.get("no_op_travel_minutes", 1) or 0))
        if already_at_destination:
            # Completing an already reached destination consumes this tick,
            # but it does not charge movement costs or reserve resources.
            reservation = []
        else:
            capacity_ok, capacity_reason = self.execution.check_action_capacity(agent, action, duration)
            if not capacity_ok:
                return False, capacity_reason
            allowed, reason, reservation = self.execution.reserve_action_costs(agent, action, parameters)
            if not allowed:
                return False, reason
        action_instance_id = f"{execution_id}:{state.get('active_action_index', 0)}"
        state["active_action"] = action_id
        state["active_action_instance"] = action_instance_id
        state["action_progress"] = 0.0
        state["active_action_duration"] = duration
        state["remaining_minutes"] = duration
        state["active_action_parameters"] = parameters
        state["active_action_reservation"] = reservation
        state["active_action_noop"] = already_at_destination
        # A running activity is bound to the definition that was validated at
        # start time.  Later God/schema changes affect new activities only;
        # they cannot silently change the cost, duration, or effects of work
        # already in progress.
        state["active_action_definition_version"] = int(action.get("definition_version", action.get("version", 1)) or 1)
        state["active_action_definition"] = copy.deepcopy(action)
        agent["initial_state"] = state
        self.store.repositories.activity.put_action_instance(
            action_instance_id, execution_id, agent["id"], action_id, "running", 0, duration,
            {"parameters": parameters, "definition_version": state["active_action_definition_version"],
             "definition_snapshot": action}, minute, minute,
        )
        self.events.append("action.started", agent["id"], minute, {"execution_id": execution_id, "action_id": action_id, "duration_minutes": duration, "no_op": already_at_destination})
        return True, ""

    def _prepare_parallel_action(self, agent: dict[str, Any], action_info: dict[str, Any], bt_data: dict[str, Any], minute: int) -> tuple[dict[str, Any] | None, str]:
        action = self._action_definition(action_info)
        if not action:
            return None, f"action is not registered: {action_info.get('action_id')}"
        if reason := generated_action_unavailable(self.store, action, agent, minute):
            return None, reason
        state = dict(agent.get("initial_state") or {})
        parameters = self.execution.resolve_activity_parameters(dict(action_info.get("parameters") or {}), state)
        parameters = self.execution.apply_action_parameter_defaults(agent, action, parameters)
        action = pin_execution_recipe(self.store, action, parameters, bt_data)
        already_at_destination = bool(
            action.get("requires_destination")
            and action.get("completion", {}).get("if_already_at_destination")
            and parameters.get("location_id") == state.get("location_id")
        )
        target, target_error = self.targets.resolve(agent, parameters)
        if target_error:
            return None, target_error
        if target:
            for key in self.targets.TARGET_KEYS:
                if parameters.get(key):
                    parameters[key] = target["id"]
        location_reason = stock_location_error(action, parameters, str(state.get("location_id") or ""), self.store.repositories, self.targets)
        if location_reason:
            return None, location_reason
        context = execution_condition_context(self.store, self.targets.canonical_id, agent, action, parameters, target, minute)
        condition_target = {**parameters, **(target or {})}
        world = self.store.repositories.metadata.get("world_properties", {}) or {}
        denial = self.rules.rule_compiler.denial(
            action=action,
            agent=agent,
            target=condition_target,
            context=context,
            world=world,
        )
        if denial:
            return None, denial["message"]
        for predicate in action.get("preconditions", []) or []:
            if not self.rules.conditions.evaluate(str(predicate), agent=agent, target=condition_target, context=context, world=world):
                return None, f"precondition failed: {predicate}"
        duration = self.execution.action_duration(agent, action, parameters, state.get("location_id"))
        if already_at_destination:
            reservation = []
        else:
            capacity_ok, capacity_reason = self.execution.check_action_capacity(agent, action, duration)
            if not capacity_ok:
                return None, capacity_reason
            probe = copy.deepcopy(agent)
            allowed, reason, reservation = self.execution.reserve_action_costs(probe, action, parameters, commit=False)
            if not allowed:
                return None, reason
        return {"action": action, "parameters": parameters, "target": target, "duration": duration, "reservation": reservation, "no_op": already_at_destination}, ""

    def _progress_parallel_group(self, agent: dict[str, Any], execution_id: str, behavior_id: str, bt_data: dict[str, Any], index: int, minute: int) -> bool:
        state = dict(agent.get("initial_state") or {})
        actions = bt_data["actions"]
        group = actions[index].get("parallel_group")
        group_items: list[tuple[int, dict[str, Any]]] = []
        for item_index in range(index, len(actions)):
            if actions[item_index].get("parallel_group") != group:
                break
            group_items.append((item_index, actions[item_index]))
        active = state.get("active_parallel_actions")
        if not active:
            prepared: list[tuple[int, dict[str, Any], dict[str, Any]]] = []
            for item_index, item in group_items:
                info, error = self._prepare_parallel_action(agent, item, bt_data, minute)
                if error:
                    return self._fail_behavior_step(agent, execution_id, behavior_id, actions[index], error, minute)
                prepared.append((item_index, item, info or {}))
            error = self._reserve_parallel_group(agent, [info for _, _, info in prepared])
            if error:
                return self._fail_behavior_step(agent, execution_id, behavior_id, actions[index], error, minute)
            active = {}
            for item_index, item, info in prepared:
                action = info["action"]
                action_id = item["action_id"]
                action_instance_id = f"{execution_id}:parallel:{item_index}"
                definition_version = int(action.get("definition_version", action.get("version", 1)) or 1)
                active[str(item_index)] = {
                    "action_id": action_id,
                    "parameters": info["parameters"],
                    "target": info["target"],
                    "duration": info["duration"],
                    "remaining": info["duration"],
                    "action_instance_id": action_instance_id,
                    "reservation": info.get("reservation", []),
                    "no_op": bool(info.get("no_op")),
                    "definition_version": definition_version,
                    "definition_snapshot": copy.deepcopy(action),
                }
                self.store.repositories.activity.put_action_instance(
                    action_instance_id, execution_id, agent["id"], action_id, "running", 0, info["duration"],
                    {"parameters": info["parameters"], "definition_version": definition_version,
                     "definition_snapshot": action}, minute, minute,
                )
                self.events.append("action.started", agent["id"], minute, {"execution_id": execution_id, "action_id": action_id, "duration_minutes": info["duration"], "parallel_group": group})
            state["active_parallel_actions"] = active
            state["active_action"] = "parallel"
            state["active_action_index"] = index
            agent["initial_state"] = state
        completed_count = 0
        for item_index, entry in list(active.items()):
            if int(entry["remaining"]) == 0:
                completed_count += 1
                continue
            action = self._action_definition(entry)
            if not action:
                self._fail_behavior_step(agent, execution_id, behavior_id, actions[index], f"action is not registered: {entry['action_id']}", minute)
                return False
            action = pin_execution_recipe(self.store, action, entry["parameters"], bt_data)
            if not entry.get("no_op"):
                self.execution.apply_action_progress(agent, action)
            remaining = max(0, int(entry["remaining"]) - 1)
            elapsed = int(entry["duration"]) - remaining
            self.store.repositories.activity.update_action_instance(entry["action_instance_id"], status="succeeded" if remaining == 0 else "running", elapsed_minutes=elapsed, remaining_minutes=remaining, updated_minute=minute)
            if remaining == 0:
                failure = self._action_failure_reason(agent, action, entry["parameters"], entry.get("target"), minute)
                if failure:
                    self._fail_behavior_step(agent, execution_id, behavior_id, actions[index], failure, minute)
                    return False
                success_failure, information_result = self._complete_action_effects(
                    agent,
                    action,
                    entry["parameters"],
                    minute,
                    target=entry.get("target"),
                    reservations=entry.get("reservation") or [],
                )
                if success_failure:
                    self._fail_behavior_step(agent, execution_id, behavior_id, actions[index], success_failure, minute)
                    return False
                action_result = str((information_result or {}).get("result") or action.get("success", {}).get("result", "completed"))
                state = dict(agent.get("initial_state") or {})
                state["last_action_result"] = action_result
                agent["initial_state"] = state
                self.events.append("action.completed", agent["id"], minute, {"execution_id": execution_id, "action_id": entry["action_id"], "parallel_group": group, "parameters": entry["parameters"], "result": action_result})
                completed_count += 1
            entry["remaining"] = remaining
        remaining_values = [int(entry["remaining"]) for entry in active.values()]
        state = dict(agent.get("initial_state") or {})
        state["active_parallel_actions"] = active
        state["remaining_minutes"] = max(remaining_values or [0])
        state["action_progress"] = round(min(1 - int(entry["remaining"]) / max(1, int(entry["duration"])) for entry in active.values()), 4) if active else 1.0
        if completed_count == len(active):
            clear_active_action(state)
            state["action_progress"] = 1.0
            agent["initial_state"] = state
            self._continue_behavior_after_step(agent, execution_id, behavior_id, actions, index + len(group_items), minute)
        else:
            agent["initial_state"] = state
            self.store.repositories.activity.update_bt_instance(execution_id, status="executing", current_node=index, updated_minute=minute)
            self.store.repositories.entities.update_agent(agent["id"], agent)
        return False

    def _reserve_parallel_group(self, agent: dict[str, Any], prepared: list[dict[str, Any]]) -> str:
        """Reserve all concurrent costs before any Action in the group starts."""

        staged_agent = copy.deepcopy(agent)
        group_outputs: Counter[str] = Counter()
        try:
            with self.store.transaction(savepoint=True):
                for info in prepared:
                    if info["no_op"]:
                        continue
                    allowed, reason, reservation = self.resources.reserve(
                        staged_agent, info["action"], info["parameters"], group_outputs=group_outputs,
                    )
                    if not allowed:
                        raise _ActionRejected(reason)
                    info["reservation"] = reservation
                    recipe = execution_recipe(self.store, info["action"], info["parameters"].get("recipe_id"))
                    for output in (recipe or {}).get("outputs") or []:
                        group_outputs[output["item"]] += output["quantity"]
        except _ActionRejected as exc:
            return str(exc)
        agent["inventory"] = staged_agent.get("inventory") or {}
        return ""

    def progress_agent(self, agent: dict[str, Any], minute: int) -> None:
        state = dict(agent.get("initial_state") or {})
        if state.get("status") not in {"executing", "paused"} or state.get("status") == "paused":
            return
        execution_id = state.get("active_bt_instance")
        behavior_id = state.get("active_behavior_id")
        if not execution_id or not behavior_id:
            return
        bt_rows = self.store.repositories.activity.get_behavior_instance(execution_id)
        if bt_rows is None:
            state["status"] = "failed"
            state["last_platform_result"] = {"status": "failed", "message": "BT instance is missing."}
            agent["initial_state"] = state
            self.store.repositories.entities.update_agent(agent["id"], agent)
            return
        execution = bt_rows["data"]
        bt_data = self.store.repositories.activity.execution_plan(execution)
        actions = bt_data.get("actions", [])
        index = int(state.get("active_action_index", bt_rows["current_node"] or 0))
        while True:
            index = self._advance_behavior_controls(agent, execution_id, behavior_id, actions, index, minute)
            if index is None:
                return
            step = actions[index]
            if step.get("parallel_group"):
                if not self._progress_parallel_group(agent, execution_id, behavior_id, bt_data, index, minute):
                    return
            elif not self._progress_single_action(agent, execution_id, behavior_id, bt_data, index, minute):
                return
            index = agent["initial_state"]["active_action_index"]

    def _advance_behavior_controls(
        self, agent: dict[str, Any], execution_id: str, behavior_id: str,
        actions: list[dict[str, Any]], index: int, minute: int,
    ) -> int | None:
        state = agent["initial_state"]
        simple_context = None
        world = None
        while index < len(actions):
            state["active_action_index"] = index
            step = actions[index]
            if step.get("type") == "jump":
                index = step["to"]
            elif step.get("type") == "condition":
                if simple_context is None:
                    metadata = self.store.repositories.metadata
                    world = metadata.world_properties()
                    simple_context = {
                        **configured_context_values(metadata.rules(), agent),
                        **calendar_context(self.store, minute),
                    }
                expression = str(step.get("expression") or "").strip()
                parameters = state.get("active_parameters") or {}
                if scope := step.get("parameters"):
                    parameters = parameters | self.execution.resolve_activity_parameters(scope, state)
                try:
                    refs = reference_paths(parse_expression(expression)) if expression else ()
                except ExpressionSyntaxError:
                    refs = ()
                if all(ref.startswith(("actor.need.", "actor.urgency.", "actor.state.", "actor.inventory.", "world."))
                       or ref in {"actor.alive", "actor.id", "actor.role"}
                       or (ref.startswith("context.") and ref.removeprefix("context.") in simple_context)
                       for ref in refs):
                    target, context = None, simple_context
                else:
                    target, _ = self.targets.resolve(agent, parameters)
                    context = execution_condition_context(self.store, self.targets.canonical_id, agent, {}, parameters, target, minute)
                    context.update(conflict_context(self.store, agent["id"], self.targets.visible_agents(agent)))
                if expression and self.rules.conditions.evaluate(
                    expression, agent=agent, target={**parameters, **(target or {})},
                    context=context, world=world,
                ):
                    index += 1
                elif "on_failure" in step and not state.get("active_action") and not state.get("active_parallel_actions"):
                    index = step["on_failure"]
                    state.update({"action_progress": 0.0, "last_action_result": None})
                elif self._fail_behavior_step(agent, execution_id, behavior_id, step, f"condition failed: {expression}", minute):
                    state = agent["initial_state"]
                    index = state["active_action_index"]
                else:
                    return None
            else:
                return index
        state["active_action_index"] = index
        self._finish_behavior(agent, execution_id, behavior_id, "completed", "behavior_completed", minute)
        return None

    def _continue_behavior_after_step(
        self, agent: dict[str, Any], execution_id: str, behavior_id: str,
        actions: list[dict[str, Any]], index: int, minute: int,
    ) -> None:
        index = self._advance_behavior_controls(agent, execution_id, behavior_id, actions, index, minute)
        if index is not None:
            self.store.repositories.activity.update_bt_instance(
                execution_id, status="executing", current_node=index, updated_minute=minute,
            )
            self.store.repositories.entities.update_agent(agent["id"], agent)

    def _fail_behavior_step(
        self, agent: dict[str, Any], execution_id: str, behavior_id: str,
        step: dict[str, Any], reason: str, minute: int,
    ) -> bool:
        fallback = step.get("on_failure")
        if fallback is None:
            self._finish_behavior(agent, execution_id, behavior_id, "failed", reason, minute)
            return False
        self._fail_active_actions(agent, minute)
        state = agent["initial_state"]
        clear_active_action(state)
        state.update({"active_action_index": fallback, "action_progress": 0.0, "last_action_result": None})
        self.store.repositories.activity.update_bt_instance(
            execution_id, status="executing", current_node=fallback, updated_minute=minute,
        )
        self.store.repositories.entities.update_agent(agent["id"], agent)
        return True

    def _progress_single_action(
        self, agent: dict[str, Any], execution_id: str, behavior_id: str,
        bt_data: dict[str, Any], index: int, minute: int,
    ) -> bool:
        actions = bt_data["actions"]
        step = actions[index]
        state = agent["initial_state"]
        if not state.get("active_action"):
            started, reason = self._start_action(agent, execution_id, step, bt_data, minute)
            if not started:
                return self._fail_behavior_step(agent, execution_id, behavior_id, step, reason, minute)
            state = agent["initial_state"]
        action_id = state.get("active_action")
        # An already-running step may hold an older snapshot than its legacy plan.
        action = state.get("active_action_definition") or self._action_definition(step)
        if not action:
            return self._fail_behavior_step(agent, execution_id, behavior_id, step, "action_missing", minute)
        state = dict(agent.get("initial_state") or {})
        action = pin_execution_recipe(self.store, action, state.get("active_action_parameters") or {}, bt_data)
        # An idempotent destination Action still completes at this tick, but
        # its configured movement costs do not apply when already there.
        if not state.get("active_action_noop"):
            self.execution.apply_action_progress(agent, action)
            # The progress pipeline mutates the agent projection.  Reload it
            # before advancing the action cursor; otherwise the old cursor
            # snapshot would silently overwrite every per-minute cost.
            state = dict(agent.get("initial_state") or {})
        remaining = max(0, int(state.get("remaining_minutes", 1)) - 1)
        duration = max(1, int(state.get("active_action_duration", state.get("remaining_minutes", 1))))
        state["remaining_minutes"] = remaining
        state["action_progress"] = round(1 - remaining / duration, 4)
        agent["initial_state"] = state
        action_instance_id = state.get("active_action_instance")
        if action_instance_id:
            self.store.repositories.activity.update_action_instance(action_instance_id, status="succeeded" if remaining == 0 else "running", elapsed_minutes=duration - remaining, remaining_minutes=remaining, updated_minute=minute)
        if remaining > 0:
            self.store.repositories.activity.update_bt_instance(execution_id, status="executing", current_node=index, updated_minute=minute)
            self.store.repositories.entities.update_agent(agent["id"], agent)
            return False
        action_parameters = state.get("active_action_parameters", {})
        completed_noop = bool(state.get("active_action_noop"))
        departure = state.get("location_id")
        failure = self._action_failure_reason(agent, action, action_parameters, self.targets.resolve(agent, action_parameters)[0], minute)
        if failure:
            self._fail_behavior_step(agent, execution_id, behavior_id, step, failure, minute)
            return False
        resolved_target = self.targets.resolve(agent, action_parameters)[0]
        success_failure, information_result = self._complete_action_effects(
            agent,
            action,
            action_parameters,
            minute,
            target=resolved_target,
            reservations=state.get("active_action_reservation") or [],
        )
        if success_failure:
            self._fail_behavior_step(agent, execution_id, behavior_id, step, success_failure, minute)
            return False
        self._record_declared_capability_evidence(agent, action, action_parameters, minute)
        action_result = str((information_result or {}).get("result") or action.get("success", {}).get("result", "completed"))
        state = dict(agent.get("initial_state") or {})
        state["last_action_result"] = action_result
        agent["initial_state"] = state
        self.events.append("action.completed", agent["id"], minute, {"execution_id": execution_id, "action_id": action_id, "parameters": action_parameters, "result": action_result})
        if action.get("verb") in {"move", "travel"} and departure != state.get("location_id"):
            self._record_route_use(agent, departure, duration, minute)
        # Effects may update location, health, inventory or needs; retain that
        # projection before clearing the completed action fields.
        state = dict(agent.get("initial_state") or {})
        clear_active_action(state)
        state["active_action_index"] = index + 1
        state["action_progress"] = 1.0
        agent["initial_state"] = state
        if completed_noop:
            self.store.repositories.entities.update_agent(agent["id"], agent)
            return True
        self._continue_behavior_after_step(agent, execution_id, behavior_id, actions, index + 1, minute)
        return False

    def _record_route_use(self, agent: dict[str, Any], departure: str | None, duration: int, minute: int) -> None:
        repositories = self.store.repositories
        observations = (repositories.metadata.rules().get("travel") or {}).get("observed_routes") or []
        arrival = agent["initial_state"].get("location_id")
        for route in observations:
            if (route["from"], route["to"]) != (departure, arrival) or duration > route["max_minutes"]:
                continue
            if not self.rules.conditions.evaluate(route["when"], agent=agent, world=repositories.metadata.world_properties()):
                continue
            recent = repositories.events.recent_events_by_types(
                ["route.used"], location_id=arrival, since_minute=minute - (minute % 1440), limit=8,
            )
            if not any(event.get("from") == departure for event in recent):
                self.events.append("route.used", agent["id"], minute, {
                    "from": departure, "location_id": arrival, "minutes": duration,
                    "summary": route["summary"].replace("{minutes}", str(duration)),
                })

    def _record_declared_capability_evidence(
        self,
        agent: dict[str, Any],
        action: dict[str, Any],
        parameters: dict[str, Any],
        minute: int,
    ) -> None:
        """Record only capability evidence declared for the completed Action.

        Recipe effects may name a narrower capability than the generic craft
        Action, so those explicit declarations take precedence. Other Actions
        use the imported Capability ``uses`` catalog. This records evidence;
        Reflection still decides whether to request a bounded level update.
        """

        explicit: set[str] = set()
        for effect in list(action.get("effects") or []) + list(action.get("capability_effects") or []):
            if not isinstance(effect, dict):
                continue
            if str(effect.get("type") or effect.get("op") or "") in {"capability_xp", "capability.add_xp"} and effect.get("capability"):
                explicit.add(str(effect["capability"]))
        recipe_id = parameters.get("recipe_id")
        if recipe_id:
            recipe = execution_recipe(self.store, action, recipe_id)
            for effect in (recipe or {}).get("effects", []) or []:
                if isinstance(effect, dict) and str(effect.get("type") or effect.get("op") or "") in {"capability.add_xp", "capability_xp"} and effect.get("capability"):
                    explicit.add(str(effect["capability"]))

        owned = {str(item) for item in (agent.get("capabilities") or {})}
        action_id = str(action.get("id") or "")
        for definition in self.store.repositories.entities.get_definitions("capability_def"):
            capability = str(definition.get("id") or "")
            uses = {str(item) for item in (definition.get("uses") or [])}
            if not capability or capability not in owned or capability in explicit or action_id not in uses:
                continue
            self.events.append(
                "capability.evidence",
                agent["id"],
                minute,
                {"capability": capability, "source": action_id, "xp_rule": definition.get("xp_rule"), "requires_agent_review": True},
            )

    def _action_failure_reason(self, agent: dict[str, Any], action: dict[str, Any], parameters: dict[str, Any], target: dict[str, Any] | None, minute: int) -> str | None:
        condition = str((action.get("failure") or {}).get("condition") or "").strip()
        if not condition:
            return None
        if error := condition_syntax_error(condition):
            return f"invalid failure condition: {error}"
        if condition in {"actor.alive", "actor.incapacitated"}:
            failed = self.rules.conditions.evaluate(condition, agent=agent)
        else:
            context = execution_condition_context(self.store, self.targets.canonical_id, agent, action, parameters, target, minute)
            failed = self.rules.conditions.evaluate(condition, agent=agent, target={**parameters, **(target or {})}, context=context, world=self.store.repositories.metadata.get("world_properties", {}) or {})
        if failed:
            return str((action.get("failure") or {}).get("result") or condition)
        return None

    def _action_success_reason(self, agent: dict[str, Any], action: dict[str, Any], parameters: dict[str, Any], target: dict[str, Any] | None, minute: int) -> str | None:
        """Return a failure result when a machine-checkable postcondition fails.

        Configured result labels remain descriptive contracts.  Only predicates
        understood by the generic ConditionEngine are enforced here; unknown
        labels are satisfied by the configured effect/information pipeline and
        retain their normal result text.
        """

        success = action.get("success") or {}
        condition = str(success.get("condition") or "").strip()
        if not condition:
            return None
        self_only = condition in {"actor.alive", "actor.incapacitated"}
        context = None if self_only else execution_condition_context(self.store, self.targets.canonical_id, agent, action, parameters, target, minute)
        verdict = self.rules.conditions.evaluate_known(
            condition,
            agent=agent,
            target={**parameters, **(target or {})},
            context=context,
            world=self.store.repositories.metadata.get("world_properties", {}) or {},
            allow_outcome_label=True,
        )
        if verdict is False:
            return str(success.get("failure_result") or f"success condition failed: {condition}")
        return None

    def _complete_action_effects(
        self,
        agent: dict[str, Any],
        action: dict[str, Any],
        parameters: dict[str, Any],
        minute: int,
        *,
        target: dict[str, Any] | None = None,
        reservations: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, dict[str, Any] | None]:
        """Apply one Action's effects atomically with its postcondition.

        A configured success condition is part of the commit contract.  If a
        machine-checkable postcondition is false, neither the effect nor its
        information/result event may remain in SQLite.  This prevents a
        failed Action from publishing a success story or leaving a partial
        world mutation behind.
        """

        # Another resident can finish the shared outcome while this work is in flight.
        if reason := generated_action_unavailable(self.store, action, agent, minute):
            return reason, None
        original_agent = copy.deepcopy(agent)
        try:
            with self.store.transaction(savepoint=True):
                effect_errors = self.action_effects.apply(
                    agent, action, parameters, minute, target=target, reservations=reservations,
                )
                if effect_errors:
                    raise _ActionRejected("; ".join(dict.fromkeys(effect_errors)))
                if failure := self._action_success_reason(agent, action, parameters, target, minute):
                    raise _ActionRejected(failure)
                return None, self.action_information.record(agent, action, parameters, minute)
        except Exception as exc:
            agent.clear()
            agent.update(original_agent)
            if isinstance(exc, _ActionRejected):
                return str(exc), None
            # A withdrawal is a two-phase transaction.  The stock change and
            # its completed fact roll back together, while the already
            # committed started fact remains.  Convert the failure into a
            # normal failed outcome so the failed fact and the actor's failed
            # terminal state can commit.
            if any(
                isinstance(effect, dict)
                and str(effect.get("type") or effect.get("op") or "") == "resource_withdrawal"
                for effect in (action.get("effects") or [])
            ):
                return f"resource.withdrawal.failed: {exc}", None
            if any(
                isinstance(effect, dict)
                and str(effect.get("type") or effect.get("op") or "") == "resource_take"
                for effect in (action.get("effects") or [])
            ):
                return f"resource.take.failed: {exc}", None
            raise

    def abort_active_behavior(self, agent: dict[str, Any], reason: str, minute: int) -> bool:
        """Fail the behavior the character is executing, if any.

        Used when the character can no longer act (for example on
        incapacitation): the in-flight reservations are released and the
        outcome is recorded as a failure instead of leaving a behavior that
        no tick will ever progress.  Returns whether a behavior was active.
        """

        state = agent.get("initial_state") or {}
        execution_id = state.get("active_bt_instance")
        behavior_id = state.get("active_behavior_id")
        if not execution_id or not behavior_id:
            return False
        self._finish_behavior(agent, str(execution_id), str(behavior_id), "failed", reason, minute)
        return True

    def _fail_active_actions(self, agent: dict[str, Any], minute: int) -> None:
        state = agent.get("initial_state") or {}
        reservations = list(state.get("active_action_reservation") or [])
        action_ids = [state["active_action_instance"]] if state.get("active_action_instance") else []
        for entry in (state.get("active_parallel_actions") or {}).values():
            if int(entry["remaining"]) > 0:
                reservations.extend(entry.get("reservation") or [])
                action_ids.append(entry["action_instance_id"])
        self.resources.release(agent, reservations)
        for action_id in action_ids:
            self.store.repositories.activity.set_action_status(action_id, "failed", minute)

    def _finish_behavior(self, agent: dict[str, Any], execution_id: str, behavior_id: str, status: str, result: str, minute: int) -> None:
        state = dict(agent.get("initial_state") or {})
        bt_row = self.store.repositories.activity.get_behavior_instance(execution_id)
        bt_data = bt_row["data"] if bt_row else {}
        before = dict(bt_data.get("before") or {})
        pinned = self.store.repositories.activity.execution_plan(bt_data)
        behavior_definition = self._behavior_definition(pinned, behavior_id)
        if status == "completed" and result == "behavior_completed":
            result = str(state.get("last_action_result") or result)
        outcome_effects = behavior_definition.get("outcome_effects") or []
        if status == "completed" and outcome_effects:
            failure, _ = self._complete_action_effects(
                agent, {"id": f"behavior:{behavior_id}", "effects": outcome_effects}, {}, minute,
            )
            if failure:
                status, result = "failed", failure
            state = dict(agent.get("initial_state") or {})
        if status != "completed":
            self._fail_active_actions(agent, minute)
        after = self.execution.execution_snapshot(agent)
        outcome = {
            "status": status,
            "result": result,
            "expected": dict(bt_data.get("expected") or {}),
            "actual": after,
            "delta": self.execution.execution_delta(before, after) if before else {},
            "decision": dict(bt_data.get("decision") or {}),
        }
        rule_followups: list[dict[str, Any]] = []
        matching_rules = [rule for rule in self.rules.rule_compiler.all_rules()
                          if self.rules.rule_compiler.behavior_matches(rule, behavior_definition)] if status == "completed" else []
        if matching_rules:
            location_id = (agent.get("initial_state") or {}).get("location_id")
            context = {
                "location_id": location_id,
                "current_location": entity_for_context(self.store, location_id),
                "behavior_id": behavior_id,
                **calendar_context(self.store, minute),
                "recent_event_types": recent_event_types(self.store),
            }
            world = world_trigger_context(self.store)
            for raw_rule in matching_rules:
                if not self.rules.rule_compiler.matches(raw_rule, agent=agent, target={}, context=context, world=world):
                    continue
                compiled = self.rules.rule_compiler.compile(raw_rule)
                followup = {
                    "rule": compiled["name"],
                    "rule_id": raw_rule.get("id") or compiled["name"],
                    "execution_id": execution_id,
                    "behavior_id": behavior_id,
                    "result": result,
                    "expected_effects": list(raw_rule.get("expected_effects") or []),
                    "observed_delta": outcome.get("delta") or {},
                }
                rule_followups.append(followup)
                self.events.append("world.rule.followed", agent["id"], minute, followup)
        if rule_followups:
            outcome["rule_followups"] = rule_followups
        completion_event_id = None
        if status == "completed":
            for configured in behavior_definition.get("outcome_events", []) or []:
                if not isinstance(configured, dict):
                    continue
                event_type = str(configured.get("event_type") or "").strip()
                if not event_type:
                    continue
                payload = dict(configured.get("data") or {})
                payload.update({"behavior_id": behavior_id, "result": result, "outcome": outcome})
                if configured.get("summary"):
                    payload["summary"] = str(configured["summary"])
                if configured.get("trend") is True:
                    payload["trend"] = True
                consumers = wake_consumers(configured)
                if consumers and has_narrative_wake(self.store.repositories.metadata.get("evolution", {}) or {}, consumers):
                    payload["story_source"] = True
                payload["execution_id"] = execution_id
                duplicate_event_id = None
                for existing in self.store.repositories.events.recent_events(limit=32):
                    if (
                        str(existing.get("event_type") or "") == event_type
                        and str(existing.get("actor_id") or "") == str(agent["id"])
                        and int(existing.get("world_minute", -1) or -1) == int(minute)
                        and str(existing.get("behavior_id") or "") == behavior_id
                        and str(existing.get("execution_id") or "") == execution_id
                    ):
                        duplicate_event_id = int(existing["event_id"])
                        break
                event_id = duplicate_event_id or self.events.append(event_type, agent["id"], minute, payload)
                if event_type == "behavior.completed":
                    completion_event_id = event_id
                # Publish every validated outcome to configured consumer
                # policies. The event itself remains the source of truth;
                # event groups decide whether Story/God receive it directly,
                # after a threshold, or not at all.
                self.events.wake(
                    event_id, event_type, agent["id"], minute,
                    wake={"configured": True, "followups": configured},
                )
                # An institution may account for the verified outcome event
                # emitted by a behavior (for example, a research or public
                # inspection result) instead of the generic behavior.completed
                # envelope.  Feed every configured result through the same
                # declarative selector path; no world-specific event name is
                # required and INSERT OR IGNORE keeps retries idempotent.
                self.social.record_institution_entries(
                    event_id, event_type, agent["id"], minute, payload,
                )
            for configured in behavior_definition.get("outcome_facts", []) or []:
                if not isinstance(configured, dict) or not configured.get("fact"):
                    continue
                fact_key = str(configured.get("fact_key") or f"behavior:{behavior_id}:{configured.get('id', 'outcome')}")
                self.store.repositories.memory.merge_knowledge_fact(agent["id"], fact_key, {"fact": str(configured["fact"]), "source_type": str(configured.get("source_type") or "behavior"), "source_id": behavior_id, "behavior": behavior_id, "confidence": float(configured.get("confidence", 0.8)), "observed_at": minute})
        state["status"] = "idle" if status == "completed" else "failed"
        blocked_behaviors = dict(state.get("blocked_behaviors") or {})
        cooling_down = result.startswith("cooldown until")
        if status == "completed" or cooling_down or result == SOCIAL_OUTCOME_DELIVERED:
            blocked_behaviors.pop(str(behavior_id), None)
        else:
            blocked_behaviors[str(behavior_id)] = {
                "result": str(result),
                "failed_at": int(minute),
                "failed_world_revision": int(self.store.repositories.metadata.get("world_revision", 0) or 0),
            }
        state["blocked_behaviors"] = blocked_behaviors
        assignments = list(agent.get("behavior_assignments", []) or [])
        assignment_changed = False
        for assignment in assignments:
            if not isinstance(assignment, dict) or str(assignment.get("behavior_id")) != str(behavior_id):
                continue
            if cooling_down or str(assignment.get("status") or "assigned") != "assigned":
                continue
            assignment.update({
                "status": "completed" if status == "completed" else "failed",
                "completed_minute": int(minute),
                "result": str(result),
            })
            if source_id := assignment.get("source_event_id"):
                self.store.repositories.evolution.close_behavior_assignment_wake(agent["id"], str(behavior_id), int(source_id))
            assignment_changed = True
        if assignment_changed:
            agent["behavior_assignments"] = assignments[-8:]
        withdrawal = state.get("active_resource_withdrawal") if isinstance(state.get("active_resource_withdrawal"), dict) else None
        withdrawal_authorization = state.get("active_resource_authorization")
        if status != "completed" and withdrawal:
            self.events.append(
                "resource.withdrawal.failed",
                agent["id"],
                minute,
                {
                    "intent_id": str(execution_id),
                    "actor": str(agent["id"]),
                    "target": str(withdrawal.get("resource_id") or ""),
                    "reason": str(result),
                    "authorization": withdrawal_authorization,
                    "minute": int(minute),
                },
            )
        take = state.get("active_resource_take") if isinstance(state.get("active_resource_take"), dict) else None
        if status != "completed" and take:
            self.events.append(
                "resource.take.failed",
                agent["id"],
                minute,
                {
                    "intent_id": str(execution_id),
                    "actor": str(agent["id"]),
                    "target": str(take.get("resource_id") or ""),
                    "reason": str(result),
                    "minute": int(minute),
                },
            )
        state.pop("active_resource_withdrawal", None)
        state.pop("active_resource_authorization", None)
        state.pop("active_resource_take", None)
        state["active_bt_instance"] = None
        state["active_behavior_id"] = None
        clear_active_action(state)
        behavior_event_id = completion_event_id or self.events.append(
            f"behavior.{status}", agent["id"], minute,
            {"execution_id": execution_id, "behavior_id": behavior_id, "result": result, "outcome": outcome},
        )
        state.pop("last_outcome", None)
        state["last_platform_result"] = {
            "status": status, "behavior_ref": f"behavior:{behavior_id}", "result": result,
            "result_event_id": behavior_event_id,
        }
        self.store.repositories.activity.finish_bt_instance(
            execution_id, status=status, current_node=int(state.get("active_action_index", 0)),
            data=bt_data, result_event_id=behavior_event_id, updated_minute=minute,
        )
        self.projects.finish_behavior(
            f"behavior.{status}", agent["id"], minute, behavior_event_id, behavior_id,
            bt_data.get("parameters") or {}, int(bt_data.get("start_event_cursor", 0)),
            completed=status == "completed", reason=str(result),
        )
        _LOGGER.debug(
            "Behavior execution %s for %s at minute %d: before=%s outcome=%s",
            execution_id, agent["id"], minute, before, outcome,
        )
        if str(behavior_id) in blocked_behaviors:
            blocked_behaviors[str(behavior_id)]["failed_event_id"] = behavior_event_id
        agent["initial_state"] = state
        self.store.repositories.entities.update_agent(agent["id"], agent)
        if status == "completed":
            self.social.record_institution_entries(behavior_event_id, "behavior.completed", agent["id"], minute, {"execution_id": execution_id, "behavior_id": behavior_id, "result": result, "outcome": outcome})
            self.story.complete_followups(agent["id"], behavior_id, minute, behavior_event_id, result)
        else:
            self.story.block_failed_followups(agent["id"], behavior_id, minute, behavior_event_id, result)
