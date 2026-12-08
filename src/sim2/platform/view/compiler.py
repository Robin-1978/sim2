"""Compose the role-scoped context views a prompt is rendered from."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from ..memory.reflection import recent_reflection_events
from ...world.actions.conditions import ConditionEngine
from ..resource_availability import ResourceAvailability
from ..targets import TargetResolver
from ..memory.service import MemoryService
from ..perception.service import PerceptionService
from ...infra.storage.store import WorldStore
from ..authorization_view import stewardship_targets
from ...world.drives import DriveCalculator
from ..navigation import route_minutes
from ..rule_runtime import compile_rules
from ...world.schema import AttributeSchema
from ..time import world_time_view
from ...world.ui_text import resident_action_label
from .action_availability import ActionAvailabilityMixin
from .action_text import label
from .behavior_view import BehaviorViewMixin
from .character_view import CharacterViewMixin, configured_identity
from .choices import ChoiceMixin
from .decision_projection import DecisionProjectionMixin
from ...world.agent_policies import default_platform_rules, role_protocol
from .progress_view import ProgressViewMixin
from .story_view import StoryViewMixin
from .task_view import TaskViewMixin
from ...world.evolution.agent_roles import (
    role_tools,
    workflow_key,
    workflow_profile,
    workflow_prompt_profile,
    workflow_view,
    world_read_tools,
)
from .tool_registry import describe_tools
from .visible_text import VisibleTextMixin
from .world_view import WorldViewMixin


class AgentViewCompiler(
    BehaviorViewMixin,
    ActionAvailabilityMixin,
    CharacterViewMixin,
    ProgressViewMixin,
    ChoiceMixin,
    DecisionProjectionMixin,
    VisibleTextMixin,
    StoryViewMixin,
    TaskViewMixin,
    WorldViewMixin,
):
    """Build a small, role-scoped context instead of exposing database rows."""

    def __init__(self, store: WorldStore):
        self.store = store
        self.entities_repo = store.repositories.entities
        self.memory_repo = store.repositories.memory
        self.activity_repo = store.repositories.activity
        self.events_repo = store.repositories.events
        self.evolution_repo = store.repositories.evolution
        self.social_repo = store.repositories.social
        self.conditions = ConditionEngine((self.store.repositories.metadata.get("rules", {}) or {}))
        self.rule_compiler = compile_rules(self.store, self.conditions, include_catalog=False)
        self._rule_compiler_revision = int(self.store.repositories.metadata.get("world_revision", 0) or 0)
        self._visible_entity_revision: int | None = None
        self._visible_entity_replacements: list[tuple[str, str]] = []
        self._definition_cache: dict[tuple[int, str], list[dict[str, Any]]] = {}
        self.resources = ResourceAvailability(store)
        self.targets = TargetResolver(store)
        self.memory = MemoryService(store)
        self.perception = PerceptionService(store)

    def _last_platform_result(self, agent_id: str, state: dict[str, Any]) -> dict[str, Any] | None:
        result = state.get("last_platform_result")
        event_id = (result or {}).get("result_event_id")
        if type(event_id) is int:
            receipts = self.events_repo.events_by_ids([event_id])
            if receipts and receipts[0]["actor_id"] == agent_id and "outcome" in receipts[0]:
                return {**result, "outcome": receipts[0]["outcome"]}
        return result

    @contextmanager
    def _projection(self) -> Iterator[None]:
        with self.store.read_snapshot():
            if self.store.cache_revision() is not None:
                yield
                return
            # Admission previews can include definitions staged in savepoints.
            # Keep those projections local even when a later write reuses their revision.
            committed_rules = self.conditions, self.rule_compiler, self._rule_compiler_revision
            committed_names = self._visible_entity_revision, self._visible_entity_replacements
            committed_definitions = self._definition_cache
            self._rule_compiler_revision = self._visible_entity_revision = None
            self._definition_cache = {}
            try:
                yield
            finally:
                self.conditions, self.rule_compiler, self._rule_compiler_revision = committed_rules
                self._visible_entity_revision, self._visible_entity_replacements = committed_names
                self._definition_cache = committed_definitions

    def _definitions(self, table: str) -> list[dict[str, Any]]:
        """Read definitions once per committed world revision and table."""

        revision = int(self.store.repositories.metadata.get("world_revision", 0) or 0)
        key = (revision, str(table))
        cached = self._definition_cache.get(key)
        if cached is None:
            cached = self.entities_repo.get_definitions(str(table))
            self._definition_cache = {
                cache_key: value
                for cache_key, value in self._definition_cache.items()
                if cache_key[0] == revision
            }
            self._definition_cache[key] = cached
        return cached

    def _world_time(self, minute: int | None = None) -> dict[str, Any]:
        """Expose configured calendar meaning without leaking scheduler state."""

        return world_time_view(self.store, minute)

    def _prompt_sections(self, role: str) -> tuple[list[str], list[str]]:
        prompt = self.agent_prompt()
        prompt = prompt.get("agent_prompt", prompt) if isinstance(prompt, dict) else {}
        evolution = self.store.repositories.metadata.get("evolution", {}) or {}
        configured_role, _ = workflow_profile(evolution, role)
        prompt_profile = workflow_prompt_profile(evolution, role)
        protocol_lines = role_protocol(prompt, configured_role, fallback_role=prompt_profile)
        role_rules = prompt.get("role_platform_rules", {}) if isinstance(prompt, dict) else {}
        rules = list((
            (role_rules.get(configured_role) if isinstance(role_rules, dict) else None)
            or (role_rules.get(prompt_profile) if isinstance(role_rules, dict) else None)
            or prompt.get("platform_rules", [])
            or []
        )) if isinstance(prompt, dict) else []
        if not rules:
            rules = default_platform_rules(prompt_profile)
        # Attribute meanings are already rendered once under
        # ``state_attributes``.  Repeating them as platform rules only spends
        # tokens on the same sentence twice.
        return protocol_lines, rules

    def _role_tools(self, role: str) -> list[dict[str, Any]]:
        evolution = self.store.repositories.metadata.get("evolution", {}) or {}
        return describe_tools(role_tools(evolution, role), world_reads=world_read_tools(evolution, role))

    def _authorization_stewardships(self, agent_id: str) -> list[str]:
        return stewardship_targets(self.store, agent_id)

    def _entity_name(self, value: Any) -> str:
        identifier = str(value or "")
        if not identifier:
            return ""
        try:
            return str(self.entities_repo.get_entity(identifier).get("name") or identifier)
        except KeyError:
            return identifier.replace("_", " ")

    def _world_rule_labels(self) -> dict[str, str]:
        """Map package storage keys to visible names for model-facing policy text."""

        labels: dict[str, str] = {}
        for key in (self.store.repositories.metadata.get("world_properties", {}) or {}):
            labels[str(key)] = str(key).replace("_", " ")
        for entity_type in ("resource", "material", "location", "object", "faction", "agent"):
            for item in self.entities_repo.entities_of_type(entity_type):
                if item.get("id") and item.get("name"):
                    identifier = str(item["id"])
                    name = str(item["name"])
                    labels[identifier] = name if name != identifier else identifier.replace("_", " ")
        return labels

    def _attribute_values(self, agent: dict[str, Any], state: dict[str, Any]) -> list[dict[str, Any]]:
        return self._attribute_schema().values(state, agent.get("needs", {}), agent.get("inventory", {}))

    def _attribute_schema(self) -> AttributeSchema:
        repo = self.store.repositories.metadata
        return AttributeSchema(repo.get("attributes", []) or [], repo.config_fields("rules", "needs", "vital_attribute", "capacity_attribute"))

    def _decision_briefs(self, agent_id: str, rules: dict[str, Any], agent: dict[str, Any]) -> list[dict[str, Any]]:
        events = (rules.get("decision_policy") or {}).get("wake_events") or []
        if not events:
            return []
        minute = int(self.store.repositories.metadata.get("world_minute", 0))
        world = self.store.repositories.metadata.get("world_properties", {}) or {}
        briefs = []
        for event in self.events_repo.recent_events_by_types(events, limit=20):
            deadline = event.get("deadline_minutes")
            if type(deadline) is not int or deadline <= 0 or agent_id not in (event.get("audience") or []):
                continue
            remaining = event["world_minute"] + deadline - minute
            condition = event.get("active_when")
            if remaining <= 0 or (condition and not self.conditions.evaluate(str(condition), agent=agent, target={}, context={}, world=world)):
                continue
            briefs.append({
                "event_id": event["event_id"], "event_type": event["event_type"], "summary": event.get("summary"),
                "remaining_minutes": remaining, "claimants": [self._entity_name(value) for value in event.get("claimants", [])],
                "miss_cost": event.get("miss_cost"),
            })
        return sorted(briefs, key=lambda item: item["remaining_minutes"])[:3]

    def _active_action_description(self, state: dict[str, Any], definition: dict[str, Any]) -> str | None:
        action_id = state.get("active_action")
        description = definition.get("description") or (label(str(action_id)) if action_id else None)
        if (state.get("active_action_parameters") or {}).get("kind"):
            setting = self.store.repositories.metadata.setting()
            labels = (setting.get("ui") or {}).get("resident_actions") or {}
            return resident_action_label(state, labels) or description
        return description

    def build_interaction_view(
        self, agent_id: str, interaction: dict[str, Any], *, trade: bool,
    ) -> dict[str, Any]:
        """Project a reply from the character's scene and relevant testimony."""

        agent = self.entities_repo.get_agent(agent_id)
        state = agent.get("initial_state") or {}
        location_id = state.get("location_id")
        try:
            location = self.entities_repo.get_entity(location_id) if location_id else {}
        except KeyError:
            location = {}
        metadata = self.store.repositories.metadata
        role = "agent_decision"
        protocol, rules = self._prompt_sections(role)
        subject = " ".join(str(interaction.get(key) or "") for key in ("from", "topic", "message"))
        _, memories, recent, durable, facts = self._memory_context(agent, location, location_id, [], [], subject=subject[:500])
        return {
            "context_version": "1", "role": role, "world_time": self._world_time(),
            "world_revision": metadata.world_revision(), "agent_revision": agent.get("agent_revision", 0),
            "self": {"id": agent_id, "name": agent.get("name", agent_id), "role": agent.get("role", "agent"),
                     "status": state.get("status", "idle"), "location": location.get("name", location_id)},
            "identity": {"traits": agent.get("traits", {}), "beliefs": [], "capabilities": {}},
            "needs": agent.get("needs", {}), "drives": [], "executable_behaviors": [],
            "tools": self._role_tools(role), "prompt_protocol": protocol, "platform_rules": rules,
            "active_task": {
                "action": self._active_action_description(state, state.get("active_action_definition") or {}),
                "remaining_minutes": state.get("remaining_minutes"),
            },
            "nearby_entities": self.perception.nearby_entities(agent_id, location_id, limit=4) if location_id else [],
            "known_facts": facts, "memories": memories, "short_term_memories": recent,
            "long_term_memories": durable, "direct_relationships": self._relationship_view(agent_id),
            "open_trade_offers": self._trade_offer_view(agent_id, offer_id=interaction.get("offer_id")) if trade else [],
        }

    def attemptable_behavior_ids(self, actor_id: str) -> set[str]:
        decision = self.build_decision_view(actor_id, role="agent_decision")
        entries = (
            *decision.get("executable_behaviors", ()),
            *(item for item in decision.get("blocked_behaviors", ()) if item.get("attemptable")),
        )
        return {str(item.get("ref", "")).removeprefix("behavior:") for item in entries}

    def build_decision_view(
        self,
        agent_id: str,
        role: str = "agent_decision",
        *,
        source_event_id: int | None = None,
        include_diagnostics: bool = False,
    ) -> dict[str, Any]:
        with self._projection():
            return self._build_decision_view(agent_id, role, source_event_id, include_diagnostics)

    def _build_decision_view(
        self, agent_id: str, role: str, source_event_id: int | None, include_diagnostics: bool,
    ) -> dict[str, Any]:
        rules = self._refresh_rule_compiler()
        evolution = self.store.repositories.metadata.get("evolution", {}) or {}
        view_kind = workflow_view(evolution, role)
        try:
            agent = self.entities_repo.get_agent(agent_id)
        except KeyError:
            if view_kind == "narrative":
                context = self._build_story_view(agent_id, role, source_event_id=source_event_id)
            elif view_kind == "world":
                context = self._build_world_view(agent_id, role)
            else:
                raise
            context["workflow_view"] = view_kind
            context["prompt_profile"] = workflow_prompt_profile(evolution, role)
            return context
        frame = self._decision_frame(agent_id, agent, rules)
        workflow = workflow_key(evolution, role)
        minute = int(self.store.repositories.metadata.get("world_minute", 0))
        denial_memories = [
            {
                "event_id": event["event_id"], "behavior": event["behavior"], "behavior_id": event["behavior_id"],
                "target": event["target"], "scope": event["scope"], "reason": event.get("reason"),
                "rule": event.get("rule_id", ""), "authority": event.get("authority"), "minute": event["minute"],
            }
            for event in self.events_repo.recent_access_denials(agent_id, minute)
        ]
        for bt_id in frame.catalog_ids:
            entry = self._compile_behavior(frame, bt_id, denial_memories=denial_memories)
            if entry is None:
                continue
            if entry.get("eligibility", {}).get("available", True):
                frame.available.append(entry)
            else:
                frame.blocked.append(entry)
        choices = self._assign_choices([*frame.available, *frame.blocked])
        available = choices[:len(frame.available)]
        blocked = choices[len(frame.available):]
        diagnostics = frame.diagnostics
        contested_actions = [
            {
                "choice": item.get("choice"),
                "ref": item.get("ref"),
                **dict(item.get("risk") or {}),
            }
            for item in available
            if item.get("risk")
        ]
        violation_view = self._violation_view(agent_id)
        state, location_id, current_location = frame.state, frame.location_id, frame.current_location
        bt_defs, action_defs = frame.bt_defs, frame.action_defs
        nearby = self.perception.nearby_entities(agent_id, location_id, limit=8)
        known_routes = []
        for route_id in (current_location.get("routes", []) if isinstance(current_location, dict) else []):
            try:
                known_routes.append(self.entities_repo.get_entity(str(route_id)).get("name", str(route_id)))
            except KeyError:
                known_routes.append(str(route_id))
        active_behavior_id = state.get("active_behavior_id")
        active_action_id = state.get("active_action")
        active_behavior = bt_defs.get(active_behavior_id, {})
        active_action = state.get("active_action_definition") or action_defs.get(active_action_id, {})
        action_description = self._active_action_description(state, active_action)
        available_actions = [
            {"choice": action.get("agent_label") or label(str(action.get("id", "action"))), "name": action.get("agent_label") or label(str(action.get("id", "action"))), "summary": action.get("agent_summary") or label(str(action.get("id", "action")))}
            for action in action_defs.values()
        ]
        needs = agent.get("needs", {})
        drives = DriveCalculator(self.store.repositories.metadata.get("rules", {})).calculate(agent)
        drive_model = (self.store.repositories.metadata.get("rules", {}) or {}).get("motivation_model", {})
        memory_query, memories, short_term_memories, long_term_memories, known_facts = self._memory_context(agent, current_location, location_id, available, drives)
        research_tracks = self._research_tracks(frame)
        relationships = self._relationship_view(agent_id)
        authorization = self.store.repositories.authorization
        stewarded_targets = self._authorization_stewardships(agent_id)
        pending_access_requests = [
            {
                "request_id": item.get("request_id"),
                "requester": self._entity_name(item.get("requester")),
                "behavior": item.get("behavior"),
                "target": self._entity_name(item.get("target")),
                "scope": item.get("scope"),
                "reason": item.get("reason"),
                "created_minute": item.get("created_minute"),
            }
            for item in authorization.list_requests(
                status="pending", visible_to=agent_id, target_ids=stewarded_targets, limit=6,
            )
        ]
        active_delegations = [
            {
                "delegation_id": item.get("delegation_id"),
                "source": self._entity_name(item.get("source")),
                "target": self._entity_name(item.get("target")),
                "scope": item.get("scope"),
                "granted_by": self._entity_name(item.get("granted_by")),
                "granted_at": item.get("granted_at"),
            }
            for item in authorization.list_delegations(
                status="active", visible_to=agent_id, target_ids=stewarded_targets, limit=6,
            )
        ]
        recent_actions, recent_outcomes = self._recent_activity(agent_id, bt_defs)
        if workflow == "agent_reflection":
            recent_actions = [self._humanize_record(event) for event in recent_reflection_events(self.store, agent_id)]
        observation_facts = []
        if current_location:
            observation_facts.append(f"You are at {current_location.get('name', location_id)}.")
        observation_facts.extend(
            f"{item.get('name', item.get('id', 'Someone'))} is nearby."
            for item in nearby[:4]
        )
        prompt_protocol, platform_rules = self._prompt_sections(role)
        decision_constraints = self._decision_constraints(frame, needs)
        capability_update_candidates = self._capability_update_candidates(agent_id, agent, rules)
        pending_institutions, active_institutions, institution_ledgers = self._institution_view()
        story_goals, behavior_assignments, active_story_beats, active_story_threads = self._agent_story_view(agent_id, agent)
        active_remaining = int(state.get("remaining_minutes", 0) or 0)
        active_duration = int(state.get("active_action_duration", 0) or 0)
        active_progress = (
            max(0.0, min(1.0, (active_duration - active_remaining) / active_duration))
            if active_duration > 0
            else 0.0
        )
        world_time = self._world_time()
        result = {
            "context_version": "1", "role": role,
            "world_revision": int(self.store.repositories.metadata.get("world_revision", 0) or 0),
            "agent_revision": int(agent.get("agent_revision", 0) or 0),
            "prompt_protocol": prompt_protocol,
            "platform_rules": platform_rules,
            "world_time": world_time,
            "self": {"id": agent_id, "name": agent.get("name", agent_id), "role": agent.get("role", "agent"), "status": state.get("status", "idle"), "location": current_location.get("name", location_id) if isinstance(current_location, dict) else location_id, "known_routes": known_routes, "faction_ids": agent.get("faction_ids", []), "attributes": self._attribute_values(agent, state), "goal": agent.get("ultimate_goal")},
            "identity": configured_identity(agent),
            "goal_tags": agent.get("goal_tags", []),
            "capability_history": self.activity_repo.list_capability_progress(agent_id, limit=5),
            "capability_update_candidates": capability_update_candidates,
            "needs": needs, "inventory": agent.get("inventory", {}), "injuries": state.get("injuries", []),
            "drives": drives[:5], "drive_model": drive_model, "observation": {"facts": observation_facts[:6], "source": "current_state"}, "nearby_entities": nearby[:8], "known_facts": known_facts, "research_tracks": research_tracks[:8], "memories": memories, "short_term_memories": short_term_memories, "long_term_memories": long_term_memories, "memory_query": memory_query, "recent_actions": recent_actions, "recent_outcomes": recent_outcomes, "direct_relationships": relationships,
            "behavior_full_choices": max(1, int(((rules.get("decision_policy") or {}).get("full_behavior_choices", 5)) or 5)),
            "behavior_prompt_limit": (rules.get("decision_policy") or {}).get("prompt_behavior_limit"),
            "denial_memories": denial_memories,
            "pending_access_requests": pending_access_requests,
            "active_delegations": active_delegations,
            "active_task": {
                "bt": active_behavior.get("summary") or ("in progress" if active_behavior_id else None),
                "action": action_description,
                "remaining_minutes": active_remaining,
                "total_minutes": active_duration,
                "progress": round(active_progress, 4),
            },
            "open_trade_offers": self._trade_offer_view(agent_id),
            "available_actions": available_actions if workflow == "agent_reflection" else [],
            "active_world_rules": self.rule_compiler.model_view(
                self._world_rule_labels(),
                agent=agent,
                context={
                    "location_id": location_id,
                    "current_location": current_location,
                    "recent_event_types": frame.recent_event_types,
                },
                world=self.store.repositories.metadata.get("world_properties", {}) or {},
            ),
            "pending_institutions": pending_institutions,
            "active_institutions": active_institutions,
            "institution_ledgers": institution_ledgers,
            "story_goals": story_goals,
            "progression_goals": self._progression_goals(
                agent, available=available, diagnostics=diagnostics, bt_defs=bt_defs,
                day_phase=world_time.get("day_phase"),
            ),
            "behavior_assignments": behavior_assignments,
            "active_story_beats": active_story_beats,
            "active_story_threads": active_story_threads,
            "executable_behaviors": available if workflow == "agent_decision" else [],
            "blocked_behaviors": blocked if workflow == "agent_decision" else [],
            "contested_actions": contested_actions if workflow == "agent_decision" else [],
            "my_violations": violation_view["my"],
            "witnessed_violations": violation_view["witnessed"],
            "unresolved_violations": violation_view["unresolved"],
            "decision_constraints": decision_constraints if workflow == "agent_decision" else [],
            "decision_briefs": self._decision_briefs(agent_id, rules, agent) if workflow == "agent_decision" else [],
            "last_platform_result": self._with_behavior_choice(
                self._humanize_record(self._last_platform_result(agent_id, state)), bt_defs
            ),
            "tools": self._role_tools(role),
        }
        if include_diagnostics:
            result["unavailable_behavior_diagnostics"] = diagnostics
            authorized = {
                str(ref) for ref in frame.catalog_ids
                if ref in frame.bt_defs and "trade" in frame.bt_defs[ref].get("goal_tags", [])
            }
            visible = {
                row["ref"].removeprefix("behavior:"): row
                for row in available if row["ref"].removeprefix("behavior:") in authorized
            }
            complete = [
                name for name, row in visible.items()
                if all(row.get(key) for key in ("summary", "purpose", "success", "failure", "why_now", "history"))
                and row["summary"] != row["choice"]
                and len(row["success"]) > 0
            ]
            result["trade_projection"] = {
                "authorized": len(authorized),
                "visible": len(visible),
                "complete": len(complete),
                "incomplete_visible": sorted(set(visible) - set(complete)),
                "not_visible": sorted(authorized - set(visible)),
            }
        return result

    def _refresh_rule_compiler(self) -> dict[str, Any]:
        """Rebuild the rule engine when a world change bumped the revision."""

        rules = self.store.repositories.metadata.get("rules", {}) or {}
        revision = int(self.store.repositories.metadata.get("world_revision", 0) or 0)
        if revision != self._rule_compiler_revision:
            self.conditions = ConditionEngine(rules)
            self.rule_compiler = compile_rules(self.store, self.conditions, include_catalog=False)
            self._rule_compiler_revision = revision
        return rules

    def _route_distance(self, origin: str | None, destination: str | None) -> int:
        return route_minutes(self.store, origin, destination)

    def _recent_event_types(self, limit: int = 120) -> list[str]:
        return self.store.repositories.events.recent_event_types(self.store.repositories.metadata.world_minute(), limit)
