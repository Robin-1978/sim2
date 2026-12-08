from __future__ import annotations

from dataclasses import dataclass

from ..infra.storage.store import WorldStore
from ..world.actions.conditions import ConditionEngine
from ..world.actions.effects import EffectPipeline
from ..world.evolution.agent_roles import actor_workflow, execution_mode, role_enabled, workflow_instance
from ..world.rules import RuleCompiler
from ..world.schema import AttributeSchema
from .targets import TargetResolver


def compile_rules(
    store: WorldStore, conditions: ConditionEngine, *, include_catalog: bool = True,
) -> RuleCompiler:
    rules = store.repositories.metadata.rules()
    world_properties = store.repositories.metadata.world_properties()
    aliases = {}
    for key in world_properties:
        aliases[str(key)] = str(key)
        aliases[str(key).replace("_", " ")] = str(key)
    for entity_type in ("resource", "material", "location", "object", "faction", "agent"):
        for item in store.repositories.entities.entities_of_type(entity_type):
            identifier, visible = str(item.get("id") or ""), str(item.get("name") or "")
            if identifier and visible:
                aliases[visible] = identifier
    aliases.update({str(key): str(value) for key, value in (rules.get("condition_aliases", {}) or {}).items()})
    return RuleCompiler(
        rules,
        conditions,
        aliases,
        known_behaviors=store.repositories.entities.get_definitions("bt_def") if include_catalog else None,
        known_actions=store.repositories.entities.get_definitions("action_def") if include_catalog else None,
        world_keys=set(world_properties.keys()),
    )


@dataclass(eq=False)
class RuntimeRules:
    """The compiled configuration shared by the services of one instance."""

    attribute_schema: AttributeSchema
    conditions: ConditionEngine
    effects: EffectPipeline
    rule_compiler: RuleCompiler

    @classmethod
    def load(cls, store: WorldStore, targets: TargetResolver) -> RuntimeRules:
        metadata = store.repositories.metadata
        rules = metadata.rules()
        attributes = metadata.attributes()
        conditions = ConditionEngine(rules)
        return cls(
            AttributeSchema(attributes, rules),
            conditions,
            EffectPipeline(attributes, resolve_location=targets.location_id),
            compile_rules(store, conditions),
        )

    def replace(self, compiled: RuntimeRules) -> None:
        self.attribute_schema = compiled.attribute_schema
        self.conditions = compiled.conditions
        self.effects = compiled.effects
        self.rule_compiler = compiled.rule_compiler


@dataclass(frozen=True)
class RuleConsumers:
    """Resolve authored role names and characters to runtime identities."""

    store: WorldStore
    targets: TargetResolver

    def resolve_evolution_consumer(self, consumer: str, actor_id: str | None = None) -> tuple[str, str | None]:
        """Resolve a configured wake target into a runtime role and actor.

        World packages use visible names at the model/configuration boundary.
        Evolution tasks use runtime roles and canonical entity IDs.  Keeping
        this conversion here prevents a rule such as ``wake: [梅岚]`` from
        becoming an unknown task role that the runner can never execute.
        """

        value = str(consumer or "").strip()
        evolution = self.store.repositories.metadata.get("evolution", {}) or {}
        if role_enabled(evolution, value):
            return workflow_instance(evolution, value), actor_id
        canonical = self.targets.canonical_id(value)
        if canonical:
            try:
                entity = self.store.repositories.entities.get_entity(canonical)
            except KeyError:
                entity = None
            if entity and str(entity.get("entity_type")) == "agent":
                actor = self.store.repositories.entities.get_agent(canonical)
                return actor_workflow(evolution, actor, "resident_turn"), canonical
        return value, actor_id

    def resolve_rule_consumer(self, consumer: str) -> tuple[str, str] | None:
        """Resolve a world signal to the identity that can actually run it."""

        value = str(consumer).strip()
        evolution = self.store.repositories.metadata.get("evolution", {}) or {}
        if role_enabled(evolution, value):
            role = workflow_instance(evolution, value)
            return (role, role) if execution_mode(evolution, role) == "service" else None
        actor_id = self.targets.canonical_id(value)
        if not actor_id:
            return None
        try:
            actor = self.store.repositories.entities.get_agent(actor_id)
        except KeyError:
            return None
        role = actor_workflow(evolution, actor, "resident_turn")
        return (role, actor_id) if role_enabled(evolution, role) else None
