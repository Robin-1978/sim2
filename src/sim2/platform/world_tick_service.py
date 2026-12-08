from __future__ import annotations

from dataclasses import dataclass

from typing import TYPE_CHECKING, Any

from ..dsl.expressions import ExpressionSyntaxError, parse_expression, reference_paths
from .context import entity_for_context, calendar_context, configured_context_values
from ..world.bindings import resolve_binding
from ..world.lifecycle import (
    BUSY_STATUSES,
    INACTIVE_STATUSES,
    INCAPACITATED_CONDITION,
    INCAPACITATED_SINCE_KEY,
    UNCONSCIOUS,
    recovery_rule,
)
from ..world.market import market_quote
from ..world.resources import entity_quantity
from .properties import set_world_property, world_property_key
from .service import PlatformService


if TYPE_CHECKING:
    from .events import EventService
    from .evolution_service import EvolutionService
    from .projects import ProjectService
    from .proposal_evaluation import WorldProposalEvaluator
    from .resources import ResourceLedger
    from .rule_runtime import RuntimeRules
    from .activity import ActivityService
    from .director.planning import DirectorService
    from .stagnation import StagnationService
    from .story_runtime import StoryService


@dataclass(frozen=True)
class MinuteEvent:
    key: str
    event_type: str
    condition: str
    edge: str
    config: dict[str, Any]


@dataclass(frozen=True)
class AgentMinuteEffect:
    rule_id: str | None
    effect: dict[str, Any]
    condition: str
    events: list[MinuteEvent]
    event_location: bool
    event_resolvers: bool

    def uses_runtime_fields(self) -> bool:
        if self.effect.get("formula"):
            return False
        for condition in (self.condition, *(event.condition for event in self.events)):
            if not condition or condition == "action.none":
                continue
            # Dynamically indexed predicates and custom actor context need the full record.
            if "[" in condition:
                return False
            try:
                paths = reference_paths(parse_expression(condition))
                if any(not path.removeprefix("agent.").removeprefix("actor.").startswith((
                    "need.", "state.", "inventory.", "world.", "context.",
                )) for path in paths):
                    return False
            except ExpressionSyntaxError:
                return False
        return True


@dataclass(eq=False, repr=False)
class WorldTickService(PlatformService):
    """One-minute effects, signals and activity progression."""

    activity: ActivityService
    director: DirectorService
    events: EventService
    evolution: EvolutionService
    projects: ProjectService
    proposal_evaluator: WorldProposalEvaluator
    resources: ResourceLedger
    rules: RuntimeRules
    stagnation: StagnationService
    story: StoryService

    def world_minute(self) -> int:
        return self.store.repositories.metadata.world_minute()

    def _apply_minute_effects(self, minute: int, *, agents: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        repo = self.store.repositories
        rules = repo.metadata.rules()
        due_effects = [
            effect for effect in (rules.get("minute_effects", []) or [])
            if minute % max(1, int(effect.get("every_minutes", 1))) == 0
        ]
        agent_effects = [self._prepare_agent_effect(effect, rules) for effect in due_effects if effect.get("scope") == "agent"]
        if agents is None:
            if all(effect.uses_runtime_fields() for effect in agent_effects):
                agents = repo.entities.agent_runtime_states()
            else:
                agents = repo.entities.list_agents()
            self._recover_incapacitated(minute, agents)
        minute_event_state = dict(repo.metadata.get("minute_effect_event_state", {}) or {})
        minute_event_state_changed = False
        world_properties = self.store.repositories.metadata.get("world_properties", {}) or {}
        static_context_values = configured_context_values(rules, include_resolvers=False)
        tick_context = {**static_context_values, **calendar_context(self.store, minute)}
        for regeneration in rules.get("resource_regeneration", []) or []:
            every = max(1, int(regeneration.get("every_minutes", 1)))
            if minute % every != 0:
                continue
            try:
                entity = self.store.repositories.entities.get_entity(str(regeneration["resource_id"]))
            except KeyError:
                continue
            state = dict(entity.get("initial_state") or {})
            key = "amount" if isinstance(entity.get("amount"), (int, float)) else "quantity"
            before = float(entity.get("amount") if key == "amount" else state.get("quantity", 0) or 0)
            cap = float(regeneration.get("cap", before) or before)
            after = min(cap, before + float(regeneration.get("amount", 0) or 0))
            if after <= before:
                continue
            if key == "amount":
                entity["amount"] = after
            else:
                state[key] = after
                entity["initial_state"] = state
            payload = {name: value for name, value in entity.items() if name not in {"id", "entity_type", "name"}}
            self.store.repositories.entities.put_entity(entity["id"], entity["entity_type"], entity["name"], payload)
            self.store.repositories.entities.sync_world_property_from_resource(entity["id"], after)
            self.events.append("resource.regenerated", None, minute, {"resource_id": entity["id"], "amount": after - before, "total": after})
        if agent_effects:
            changed_agents: list[dict[str, Any]] = []
            vital = self.rules.attribute_schema.vital_attribute()
            vital_minimum = self.rules.attribute_schema.minimum(vital) if vital else 0
            for agent in agents:
                agent_changed = False
                for effect in agent_effects:
                    state = agent.get("initial_state") or {}
                    condition = effect.condition
                    if condition == "action.none" and state.get("status") in BUSY_STATUSES:
                        continue
                    if condition and condition != "action.none" and not self.rules.conditions.evaluate(
                        condition,
                        agent=agent,
                        target={},
                        context={
                            **tick_context,
                            "current_location": entity_for_context(self.store, state.get("location_id")),
                        },
                        world=world_properties,
                    ):
                        continue
                    before_needs = agent.get("needs") or {}
                    self.rules.effects.apply(agent, effect.effect)
                    agent_changed = True
                    if effect.events:
                        minute_event_state_changed = self._emit_minute_effect_events(
                            effect.rule_id,
                            effect.events,
                            agent,
                            minute,
                            state,
                            before_needs,
                            event_state=minute_event_state,
                            resolver_rules=rules if effect.event_resolvers else None,
                            include_location=effect.event_location,
                            world=world_properties,
                            static_context=tick_context,
                        ) or minute_event_state_changed
                    state = agent.get("initial_state") or {}
                    vital_value = float(state.get(vital, 1) or 0) if vital else 1
                    if vital and vital_value <= vital_minimum and state.get("status") not in INACTIVE_STATUSES:
                        # An unconscious character is never progressed again, so the
                        # behavior in flight fails now (its Actions declare
                        # ``actor.incapacitated`` as a failure condition).
                        self._abort_incapacitated_behavior(agent, minute)
                        state = dict(agent.get("initial_state") or {})
                        state["status"] = UNCONSCIOUS
                        state[INCAPACITATED_SINCE_KEY] = minute
                        conditions = list(state.get("conditions") or [])
                        if INCAPACITATED_CONDITION not in conditions:
                            conditions.append(INCAPACITATED_CONDITION)
                        state["conditions"] = conditions
                        agent["initial_state"] = state
                        self.events.append("agent.incapacitated", agent["id"], minute, {"reason": effect.rule_id or "minute_effect"})
                if agent_changed:
                    changed_agents.append(agent)
            repo.entities.update_agent_runtime_bulk(changed_agents)

        for effect in due_effects:
            scope = effect.get("scope")
            if scope == "world":
                properties = dict(self.store.repositories.metadata.get("world_properties", {}) or {})
                condition = str(effect.get("condition") or "").strip()
                if condition and not self.rules.conditions.evaluate(
                    condition,
                    agent={},
                    target={},
                    world=properties,
                    context=tick_context,
                ):
                    continue
                definitions = effect.get("effects")
                if not isinstance(definitions, list) or not definitions:
                    definitions = [effect.get("effect", {}) or {}]
                changes = [
                    change for definition in definitions if isinstance(definition, dict)
                    if (change := self._apply_world_effect(definition, minute, tick_context))
                ]
                event_type = str(effect.get("event_type") or "").strip()
                if event_type:
                    payload = dict(effect.get("event_data") or {})
                    if any(isinstance(value, str) and value.startswith("world.") for value in payload.values()):
                        committed = self.store.repositories.metadata.world_properties()
                        payload = {key: committed.get(value.removeprefix("world."), value)
                                   if isinstance(value, str) and value.startswith("world.") else value
                                   for key, value in payload.items()}
                    if effect.get("event_summary"):
                        payload["summary"] = str(effect["event_summary"])
                    if len(changes) == 1 and changes[0].get("type") == "world_property_delta":
                        payload.update({
                            "property": changes[0]["property"],
                            "before": changes[0]["before"],
                            "after": changes[0]["after"],
                        })
                    elif changes:
                        payload["effects"] = changes
                    payload["rule_id"] = str(effect.get("id") or "")
                    self.events.publish(event_type, None, minute, payload, wake="configured")
            elif scope == "relationship":
                definition = effect.get("effect", {}) or {}
                relation_delta = float(definition.get("relation_strength", definition.get("delta", 0)))
                for relation in self.store.repositories.entities.list_relationships():
                    data = {key: value for key, value in relation.items() if key not in {"from", "to", "type"}}
                    data["relation_strength"] = float(data.get("relation_strength", data.get("value", 0))) + relation_delta
                    self.store.repositories.entities.put_relationship(relation["from"], relation["to"], relation["type"], data)
        if minute_event_state_changed:
            # Threshold state belongs to the whole minute. Persisting the
            # growing map after every agent/effect made a 1,000-agent tick
            # encode and decode the same JSON thousands of times.
            self.store.repositories.metadata.set("minute_effect_event_state", minute_event_state)
        self._reprice_markets(rules.get("market_quotes") or {}, minute)
        return agents

    def _reprice_markets(self, markets: dict[str, Any], minute: int) -> None:
        for key, market in markets.items():
            interval = market.get("every_minutes", 720)
            if minute % interval:
                continue
            world = self.store.repositories.metadata.get("world_properties", {}) or {}
            base = market["base"]
            previous = int(world.get(key) or base)
            available = max(0, float(world.get(market["stock"]) or 0))
            pending = [max(0, float(world.get(name) or 0)) for name in market.get("nearby_inbound", [])]
            calendar = self.store.repositories.metadata.setting().get("calendar") or {}
            day_minutes = max(1, int(calendar.get("minutes_per_day", 1440)))
            days = min(market.get("history_days", 3), max(1, minute // day_minutes))
            observed = self.store.repositories.events.sales_units_since(market["sales_event"], minute - days * day_minutes)
            expected = (float(observed) / days) if observed is not None else market["opening_demand"]
            target = expected + market.get("reserve", 0)
            price = market_quote(
                base, previous, available + sum(pending), target,
                responsiveness=market.get("responsiveness", 0.5), minimum_ratio=market.get("minimum_ratio", 0.6),
                maximum_ratio=market.get("maximum_ratio", 1.5), max_change_ratio=market.get("max_change_ratio", 0.1),
            )
            if price == previous:
                continue
            self.set_world_property(key, price)
            self.events.append("market.quote_changed", None, minute, {
                "property": key, "before": previous, "after": price,
                "available": available, "inbound": sum(pending), "expected_demand": expected,
            })

    def _apply_world_effect(self, definition: dict[str, Any], minute: int, context: dict[str, Any]) -> dict[str, Any] | None:
        """Apply one declarative world-scope effect and return its audit delta."""

        effect_type = str(definition.get("type") or definition.get("op") or "")
        if effect_type == "world_property_delta":
            properties = dict(self.store.repositories.metadata.get("world_properties", {}) or {})
            key = definition.get("world_property") or definition.get("property") or definition.get("need")
            if not key:
                return None
            key = self.world_property_key(str(key))
            before = float(properties.get(str(key), 0) or 0)
            after = before + float(definition.get("delta", 0) or 0)
            if definition.get("minimum") is not None:
                after = max(float(definition["minimum"]), after)
            if definition.get("maximum") is not None:
                after = min(float(definition["maximum"]), after)
            if abs(after - before) > 1e-12:
                after = self.set_world_property(str(key), after)["after"]
            return {"type": effect_type, "property": str(key), "before": before, "after": after}
        if effect_type == "world_property_set":
            properties = dict(self.store.repositories.metadata.get("world_properties", {}) or {})
            key = definition.get("world_property") or definition.get("property") or definition.get("need")
            if not key:
                return None
            key = self.world_property_key(str(key))
            before = properties.get(str(key))
            value = resolve_binding(definition.get("value"), context)
            value = self.set_world_property(str(key), value)["after"]
            return {"type": effect_type, "property": str(key), "before": before, "after": value}
        if effect_type == "world_resource_delta":
            resource_ref = definition.get("resource_id") or definition.get("resource")
            resource_id = str(resource_ref or "")
            resources = self.resources
            if not resource_id or resources is None:
                return None
            current = resources.world_stock(resource_id)
            if current is None:
                return None
            before = float(current.get("amount", 0) or 0)
            after = before + float(definition.get("delta", definition.get("value", 0)) or 0)
            if definition.get("minimum") is not None:
                after = max(float(definition["minimum"]), after)
            if definition.get("maximum") is not None:
                after = min(float(definition["maximum"]), after)
            caps = ((self.store.repositories.metadata.get("rules", {}) or {}).get("resource_caps", {}) or {})
            try:
                resource_entity = self.store.repositories.entities.get_entity(resource_id)
            except KeyError:
                resource_entity = {}
            cap = caps.get(resource_id) or caps.get(str(resource_entity.get("name") or "")) or {}
            if isinstance(cap, dict):
                if isinstance(cap.get("min"), (int, float)):
                    after = max(float(cap["min"]), after)
                if isinstance(cap.get("max"), (int, float)):
                    after = min(float(cap["max"]), after)
            delta = after - before
            if abs(delta) > 1e-12:
                resources._change_world_resource(resource_id, delta, actor_id=None)
            return {"type": effect_type, "resource_id": resource_id, "before": before, "after": after}
        if effect_type == "entity_state_set":
            entity_id = definition.get("entity_id") or definition.get("target_entity")
            state_key = definition.get("state") or definition.get("property")
            if not entity_id or not state_key:
                return None
            try:
                entity = self.store.repositories.entities.get_entity(str(entity_id))
            except KeyError:
                return None
            entity_state = dict(entity.get("initial_state") or {})
            before = entity_state.get(str(state_key))
            after = definition.get("value")
            entity_state[str(state_key)] = after
            entity["initial_state"] = entity_state
            self.store.repositories.entities.put_entity(
                entity["id"], entity["entity_type"], entity["name"],
                {key: value for key, value in entity.items() if key not in {"id", "entity_type", "name"}},
            )
            self.events.append(
                "entity.state_changed", None, minute,
                {"entity_id": entity["id"], "state": str(state_key), "before": before, "after": after, "source": "world_minute_effect"},
            )
            return {"type": effect_type, "entity_id": str(entity_id), "state": str(state_key), "before": before, "after": after}
        return None

    def _recover_incapacitated(self, minute: int, agents: list[dict[str, Any]]) -> None:
        """Wake unconscious characters once the configured recovery period has elapsed.

        Without ``rules.incapacitation.recovery`` the state stays absorbing.  A
        character that became unconscious through a path which did not stamp
        the minute starts its recovery clock when first seen here.
        """

        rule = recovery_rule(self.store.repositories.metadata.get("rules", {}) or {})
        vital = self.rules.attribute_schema.vital_attribute()
        if rule is None or not vital:
            return
        minimum = self.rules.attribute_schema.minimum(vital)
        maximum = self.rules.attribute_schema.maximum(vital)
        changed: list[dict[str, Any]] = []
        for agent in agents:
            if (agent.get("initial_state") or {}).get("status") != UNCONSCIOUS:
                continue
            state = dict(agent["initial_state"])
            since = state.get(INCAPACITATED_SINCE_KEY)
            if isinstance(since, bool) or not isinstance(since, (int, float)):
                state[INCAPACITATED_SINCE_KEY] = minute
                agent["initial_state"] = state
                changed.append(agent)
                continue
            elapsed = minute - int(since)
            if elapsed < rule.after_minutes:
                continue
            self._abort_incapacitated_behavior(agent, minute)
            state = dict(agent.get("initial_state") or {})
            restored = rule.restored_vital(minimum, maximum, float(state.get(vital) or minimum))
            state[vital] = restored
            state["status"] = "idle"
            state["conditions"] = [item for item in (state.get("conditions") or []) if item != INCAPACITATED_CONDITION]
            state.pop(INCAPACITATED_SINCE_KEY, None)
            agent["initial_state"] = state
            changed.append(agent)
            self.events.append(
                "agent.recovered", agent["id"], minute,
                {"after_minutes": elapsed, "attribute": vital, "value": restored},
            )
        if changed:
            self.store.repositories.entities.update_agent_runtime_bulk(changed)

    def _abort_incapacitated_behavior(self, agent: dict[str, Any], minute: int) -> None:
        if (agent.get("initial_state") or {}).get("active_bt_instance"):
            persisted = self.store.repositories.entities.get_agent(agent["id"])
            agent.update({**persisted, **agent})
            self.activity.abort_active_behavior(agent, "incapacitated", minute)

    def _emit_resource_safety_signals(self, minute: int) -> None:
        """Publish configured stock-safety signals at a crossing or repeat interval.

        A one-time crossing is the default.  Worlds with a persistent shortage
        may declare ``repeat_every_minutes`` so the same unresolved shortage
        is reviewed again after the configured interval; the signal remains
        declarative and the consumer's own cooldown still applies.
        """

        rules = self.store.repositories.metadata.get("rules", {}) or {}
        configured = rules.get("resource_safety", []) or []
        if not isinstance(configured, list):
            return
        state = dict(self.store.repositories.metadata.get("resource_safety_signal_state", {}) or {})
        changed = False
        for raw in configured:
            if not isinstance(raw, dict) or not raw.get("resource_id"):
                continue
            resource_id = str(raw["resource_id"])
            try:
                entity = self.store.repositories.entities.get_entity(resource_id)
            except KeyError:
                continue
            quantity = entity_quantity(entity)
            floor = float(raw.get("minimum_reserve", raw.get("reserve_floor", 0)) or 0)
            active = quantity <= floor
            previous_state = state.get(resource_id, False)
            if isinstance(previous_state, dict):
                previous = bool(previous_state.get("active", False))
                last_emitted = int(previous_state.get("last_emitted_minute", -10**9) or -10**9)
            else:
                previous = bool(previous_state)
                last_emitted = -10**9
            repeat_every = max(0, int(raw.get("repeat_every_minutes", 0) or 0))
            should_emit = active and (
                not previous
                or (repeat_every > 0 and int(minute) - last_emitted >= repeat_every)
            )
            if should_emit:
                event_type = str(raw.get("event_type") or "resource.safety_low")
                self.events.publish(event_type, None, minute, {
                    "resource_id": resource_id,
                    "resource_name": entity.get("name", resource_id),
                    "quantity": quantity,
                    "minimum_reserve": floor,
                    "summary": f"{entity.get('name', resource_id)} is at or below its configured reserve floor.",
                    "signal_kind": "crossing" if not previous else "repeat",
                }, wake="configured")
                state[resource_id] = {"active": active, "last_emitted_minute": int(minute)}
                changed = True
            elif active != previous:
                state[resource_id] = {"active": active, "last_emitted_minute": last_emitted}
                changed = True
        if changed:
            self.store.repositories.metadata.set("resource_safety_signal_state", state)

    @staticmethod
    def _prepare_agent_effect(rule: dict[str, Any], rules: dict[str, Any]) -> AgentMinuteEffect:
        condition = str(rule.get("condition") or "").strip()
        configured = rule.get("events") or []
        events = []
        for index, item in enumerate(configured if isinstance(configured, list) else []):
            if not isinstance(item, dict):
                continue
            event_type = str(item.get("event_type") or "").strip()
            predicate = str(item.get("condition") or condition).strip()
            if event_type and predicate:
                key = f"{rule.get('id', index)}:{item.get('id', index)}"
                events.append(MinuteEvent(key, event_type, predicate, str(item.get("edge", "each")).strip().lower(), item))
        predicates = " ".join(
            str(item.get("condition") or condition)
            for item in configured if isinstance(item, dict)
        ) if isinstance(configured, list) else ""
        include_location = "location." in predicates or "current_location" in predicates
        include_resolvers = any(f"context.{name}" in predicates for name in rules.get("context_resolvers", {}) or {})
        return AgentMinuteEffect(rule.get("id"), rule.get("effect") or {}, condition, events, include_location, include_resolvers)

    def _emit_minute_effect_events(
        self,
        rule_id: str | None,
        configured: list[MinuteEvent],
        agent: dict[str, Any],
        minute: int,
        before_state: dict[str, Any],
        before_needs: dict[str, Any],
        *,
        event_state: dict[str, Any],
        resolver_rules: dict[str, Any] | None,
        include_location: bool,
        world: dict[str, Any],
        static_context: dict[str, Any],
    ) -> bool:
        """Emit configured threshold or recurring events after a minute effect."""

        state = agent.get("initial_state") or {}
        location_id = state.get("location_id")
        context = {
            **static_context,
            "current_location": entity_for_context(self.store, location_id) if include_location else {},
            "location_id": location_id,
        }
        if resolver_rules is not None:
            context.update(configured_context_values(resolver_rules, agent))
        active_by_condition: dict[str, bool] = {}
        changed_state = False
        for event in configured:
            condition, edge, item = event.condition, event.edge, event.config
            if condition not in active_by_condition:
                active_by_condition[condition] = self.rules.conditions.evaluate(
                    condition, agent=agent, context=context, world=world,
                )
            active = active_by_condition[condition]
            state_key = f"{agent.get('id')}:{event.key}"
            previous = bool(event_state.get(state_key, False))
            if edge == "enter":
                emit = active and not previous
            elif edge == "exit":
                emit = not active and previous
            else:
                emit = active
            if emit:
                changed: dict[str, dict[str, Any]] = {}
                for key in set(before_state) | set(state):
                    before = before_state.get(key)
                    after = state.get(key)
                    if before != after:
                        changed[key] = {"before": before, "after": after}
                for key in set(before_needs) | set(agent.get("needs") or {}):
                    before = before_needs.get(key)
                    after = (agent.get("needs") or {}).get(key)
                    if before != after:
                        changed[key] = {"before": before, "after": after}
                payload = dict(item.get("data") or {})
                payload.update({"rule_id": rule_id, "edge": edge, "changes": changed})
                if item.get("summary"):
                    payload["summary"] = str(item["summary"])
                if item.get("trend") is True:
                    payload["trend"] = True
                self.events.append(event.event_type, agent["id"], minute, payload)
            if previous != active or state_key not in event_state:
                event_state[state_key] = active
                changed_state = True
        return changed_state

    def world_property_key(self, ref: str) -> str:
        return world_property_key(self.store, ref)

    def set_world_property(self, key: str, value: Any) -> dict[str, Any]:
        return set_world_property(self.store, key, value)

    def step(self) -> dict[str, Any]:
        """Commit exactly one world-minute tick."""

        completed: list[str] = []
        failed: list[str] = []
        with self.store.transaction():
            # Read the clock only after BEGIN IMMEDIATE has acquired the
            # single-writer lock. Reading it before the transaction lets two
            # concurrent HTTP / control requests both compute the same next
            # minute and apply minute effects twice.
            snapshot = self.store.world_snapshot(include_agent_revisions=False)
            # ``transaction()`` reserves the commit revision before yielding
            # to the tick body. Report the revision observed immediately
            # before this tick; events still carry the reserved new revision.
            snapshot["world_revision"] = max(0, int(snapshot["world_revision"]) - 1)
            start = int(snapshot["world_minute"])
            minute = start + 1
            self.story.expire_story_beats(minute)
            agents = self._apply_minute_effects(minute)
            entities = self.store.repositories.entities
            for index, agent in enumerate(agents):
                before = agent.get("initial_state", {}).get("active_bt_instance")
                if not before:
                    continue
                active = entities.get_agent(agent["id"])
                self.activity.progress_agent(active, minute)
                agents[index] = updated = entities.get_agent(agent["id"])
                after = updated.get("initial_state", {})
                result = after.get("last_platform_result") or {}
                if result.get("status") == "completed" and result.get("behavior_ref"):
                    completed.append(agent["id"])
                if result.get("status") == "failed" and result.get("behavior_ref"):
                    failed.append(agent["id"])
            self.store.repositories.metadata.set("world_minute", minute)
            self.events.append("world_minute.advanced", None, minute, {"minute": minute})
            self.evolution.emit_world_rule_signals(minute)
            self._emit_resource_safety_signals(minute)
            self.proposal_evaluator.evaluate_due(minute)
            self.evolution.emit_evolution_triggers(minute)
            self.stagnation.emit_stagnation_signal(minute, agents=agents)
            self.director.tick(minute)
            self.projects.expire(minute)
            self.evolution.emit_due_evolution_tasks(minute)
        return {
            "status": "advanced",
            "from_minute": start,
            "to_minute": minute,
            "snapshot_revision": int(snapshot["world_revision"]),
            "world_revision": int(self.store.repositories.metadata.get("world_revision", 0) or 0),
            "completed_agents": sorted(set(completed)),
            "failed_agents": sorted(set(failed)),
        }
