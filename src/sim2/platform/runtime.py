from __future__ import annotations

from pathlib import Path
from typing import Any

from ..world.actions.conditions import ConditionEngine
from ..world.actions.effects import EffectPipeline
from .resources import ResourceLedger
from ..world.actions.targets import TargetResolver
from ..agents.context.compiler import AgentViewCompiler
from .proposal_evaluation import WorldProposalEvaluator
from ..agents.memory.service import MemoryService
from ..agents.perception.service import PerceptionService
from ..infra.storage.store import WorldStore
from ..infra.storage.uow import UnitOfWork
from ..world.schema import AttributeSchema
from .behavior_service import BehaviorExecutionService
from .services import PlatformContext, build_platform_services
from .snapshot_service import SnapshotService
from .wake_service import WakeService


class Platform:
    """The only component allowed to commit world state changes.

    Public operations are composed from focused services. Agents still submit
    declarative intents; Platform services validate and commit them in SQLite
    transactions.
    """

    def __init__(self, db_path: Path):
        self.store = WorldStore(db_path)
        evolution = self.store.repositories.metadata.get("evolution")
        root = evolution.get("evolution", evolution) if isinstance(evolution, dict) else None
        if evolution is not None and (not isinstance(root, dict) or "roles" in root or not isinstance(root.get("agent_roles"), dict)):
            self.store.close()
            raise ValueError("This instance predates evolution.agent_roles. Create a new instance from its current world package.")
        roles = (root or {}).get("agent_roles", {})
        if any(not isinstance(role, dict) or ("workflow" in role and not isinstance(role.get("tools"), list))
               for role in roles.values()):
            self.store.close()
            raise ValueError("This instance predates explicit Agent tool grants. Create a new instance from its current world package.")
        self.uow = UnitOfWork(self.store)
        self.view = AgentViewCompiler(self.store)
        self.perception = PerceptionService(self.store)
        self.memory = MemoryService(self.store)
        rules = self.store.repositories.metadata.get("rules", {}) or {}
        self.attribute_schema = AttributeSchema(self.store.repositories.metadata.get("attributes", []) or [], rules)
        self.conditions = ConditionEngine(rules)
        self.targets = TargetResolver(self.store)
        self.effects = EffectPipeline(self.store.repositories.metadata.get("attributes", []) or [], resolve_location=self.targets.location_id)
        self.resources = ResourceLedger(self.store)
        self._service_context = PlatformContext(self, {
            "store": self.store,
            "uow": self.uow,
            "view": self.view,
            "perception": self.perception,
            "memory": self.memory,
            "attribute_schema": self.attribute_schema,
            "conditions": self.conditions,
            "effects": self.effects,
            "targets": self.targets,
            "resources": self.resources,
            "rule_compiler": None,
            "wakes": None,
            "snapshots": None,
            "proposal_evaluator": None,
        })
        self._services = build_platform_services(self._service_context)
        self.rule_compiler = self._services["api"].new_rule_compiler()
        self._service_context.set_dependency("rule_compiler", self.rule_compiler)
        self.wakes = WakeService(self.uow, self._services["api"].resolve_evolution_consumer)
        self._service_context.set_dependency("wakes", self.wakes)
        self.snapshots = SnapshotService(self.store)
        self._service_context.set_dependency("snapshots", self.snapshots)
        self.proposal_evaluator = WorldProposalEvaluator(self.store, self.targets)
        self._service_context.set_dependency("proposal_evaluator", self.proposal_evaluator)

        # Bind the public operations to their service owners and keep their signatures.
        api = self._services["api"]
        self.run = api.run
        self.status = api.status
        self.health = api.health
        self.pause = api.pause
        self.resume = api.resume
        self.inject_event = api.inject_event
        self.enter_player = api.enter_player
        self.enter_owned_player = api.enter_owned_player
        self.sync_player_template = api.sync_player_template
        self.decision_view = api.decision_view
        self.observer_view = api.observer_view
        self.map_view = api.map_view
        self.timeline = api.timeline
        self.tick_snapshot = api.tick_snapshot
        self.metrics = api.metrics
        self.export_audit = api.export_audit
        self.snapshot = api.snapshot
        self.restore_snapshot = api.restore_snapshot
        self.submit_configured_role = self._services["configured_roles"].submit
        projects = self._services["projects"]
        self.project_view = projects.view_for
        self.submit_project = projects.submit
        self.public_projects = projects.public_projects
        self.submit_behavior = self._services["intent"].submit_behavior
        self.interrupt_behavior = self._services["execution"].interrupt_behavior
        self.resume_behavior = self._services["execution"].resume_behavior
        self.step = self._services["tick"].step
        evolution = self._services["evolution"]
        self.ready_evolution_tasks = evolution.ready_evolution_tasks
        self.claim_evolution_task = evolution.claim_evolution_task
        self.recover_claimed_evolution_tasks = evolution.recover_claimed_evolution_tasks
        self.complete_evolution_task = evolution.complete_evolution_task
        self.retry_evolution_task = evolution.retry_evolution_task
        self.review_direction = self._services["agenda"].review_direction
        self.plan_structure = self._services["agenda"].tick
        learning = self._services["learning"]
        self.submit_experience = learning.submit_experience
        self.submit_capability_update = learning.submit_capability_update
        self.submit_world_progress = learning.submit_world_progress
        self.submit_belief_update = learning.submit_belief_update
        self.submit_goal_update = learning.submit_goal_update
        self.submit_behavior_proposal = learning.submit_behavior_proposal
        social = self._services["social"]
        self.submit_institution_proposal = social.submit_institution_proposal
        self.activate_institution = social.activate_institution
        self.revise_institution = social.revise_institution
        self.count_verified_evidence = social.count_verified_evidence
        self.institution_ledger = social.institution_ledger
        self.calculate_institution_allocation = social.calculate_institution_allocation
        self.submit_dialogue = social.submit_dialogue
        self.create_trade_offer = social.create_trade_offer
        self.accept_trade_offer = social.accept_trade_offer
        self.counter_trade_offer = social.counter_trade_offer
        self.reject_trade_offer = social.reject_trade_offer
        self.submit_entity_proposal = self._services["entities"].submit_entity_proposal
        self.submit_definition_proposal = self._services["definitions"].submit_definition_proposal
        self.submit_story_beat = self._services["story"].submit_story_beat
        self.submit_world_change = self._services["world_changes"].submit_world_change

    @staticmethod
    def _resolve_parameters(parameters: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
        """Resolve declarative ``context.*`` values without requiring a Platform instance."""

        return BehaviorExecutionService._resolve_parameters(parameters, state)

    def close(self) -> None:
        self._services["evolution"].close()
        self.store.close()
