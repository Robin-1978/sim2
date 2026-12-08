from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import Any

from ..world.actions.conditions import ConditionEngine
from ..world.actions.effects import EffectPipeline
from .resources import ResourceLedger
from .targets import TargetResolver
from .view.compiler import AgentViewCompiler
from .proposal_evaluation import WorldProposalEvaluator
from .memory.service import MemoryService
from .perception.service import PerceptionService
from ..infra.storage.store import WorldStore
from ..infra.storage.uow import UnitOfWork
from ..world.schema import AttributeSchema
from .behavior_service import BehaviorExecutionService
from .model_quota import model_request, model_request_available, model_requests_remaining
from .manual_waits import ManualWaitHistory
from .rule_runtime import RuleConsumers, RuntimeRules
from .services import build_platform_services
from ..world.rules import RuleCompiler
from .snapshot_service import SnapshotService
from .wake_service import WakeService
from .view.observer import ObserverViewService
from .view.player.projection import PlayerViewService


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
        self.targets = TargetResolver(self.store)
        self.resources = ResourceLedger(self.store)
        self._rules = RuntimeRules.load(self.store, self.targets)
        consumers = RuleConsumers(self.store, self.targets)
        self.wakes = WakeService(self.uow, consumers.resolve_evolution_consumer)
        self.snapshots = SnapshotService(self.store)
        self.proposal_evaluator = WorldProposalEvaluator(self.store, self.targets)
        self._services = build_platform_services(
            self.store,
            consumers=consumers,
            memory=self.memory,
            proposal_evaluator=self.proposal_evaluator,
            resources=self.resources,
            rules=self._rules,
            snapshots=self.snapshots,
            targets=self.targets,
            uow=self.uow,
            view=self.view,
            wakes=self.wakes,
        )

        # Bind the public operations to their service owners and keep their signatures.
        api = self._services.api
        self.status = api.status
        self.health = api.health
        self.world_revision = api.world_revision
        self.latest_event_id = api.latest_event_id
        self.config_version = api.config_version
        self.source_directory = api.source_directory
        self.world_artwork = api.world_artwork
        self.actor_name = api.actor_name
        self.resolve_agent_id = api.resolve_agent_id
        self.player_state = api.player_state
        self.model_usage = api.model_usage
        self.model_budget_usage = api.model_budget_usage
        self.players = PlayerViewService(
            self.store, decision=self.view, perception=self.perception, projects=self._services.projects, rules=self._rules,
        )
        self.observations = ObserverViewService(self.store)
        self.manual_waits = ManualWaitHistory(self.store)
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
        configured_roles = self._services.configured_roles
        self.configured_role_inputs = configured_roles.task_inputs
        self.configured_role_history = configured_roles.history
        self.submit_configured_role = configured_roles.submit
        projects = self._services.projects
        self.project_view = projects.view_for
        self.project_review_view = projects.review_view
        self.submit_project = projects.submit
        self.public_projects = projects.public_projects
        self.submit_behavior = self._services.intent.submit_behavior
        self.interrupt_behavior = self._services.execution.interrupt_behavior
        self.resume_behavior = self._services.execution.resume_behavior
        self.step = self._services.tick.step
        self.world_minute = self._services.tick.world_minute
        evolution = self._services.evolution
        self.ready_evolution_tasks = evolution.ready_evolution_tasks
        self.ready_evolution_task_ids = evolution.ready_evolution_task_ids
        self.prepare_evolution_turn = evolution.prepare_evolution_turn
        self.claim_evolution_task = evolution.claim_evolution_task
        self.evolution_claim = evolution.evolution_claim
        self.evolution_config = evolution.evolution_config
        self.evolution_contract_view = evolution.evolution_contract_view
        self.evolution_task_identity = evolution.evolution_task_identity
        self.commit_evolution_intent = evolution.commit_evolution_intent
        self.behavior_outcome_evidence = self._services.events.behavior_outcome_evidence
        self.recover_claimed_evolution_tasks = evolution.recover_claimed_evolution_tasks
        self.complete_evolution_task = evolution.complete_evolution_task
        self.retry_evolution_task = evolution.retry_evolution_task
        self.structural_progress = self._services.structural_tasks.structural_progress
        self.commit_structural_intent = self._services.structural_tasks.commit_structural_intent
        self.structural_missing_content = self._services.structural_tasks.missing_content
        self.record_model_call = self._services.model_audit.record_model_call
        self.model_request = partial(model_request, self.store)
        self.model_request_available = partial(model_request_available, self.store)
        self.model_requests_remaining = partial(model_requests_remaining, self.store)
        self.scheduling = self._services.scheduling
        self.residents = self._services.residents
        self.review_direction = self._services.director.review_direction
        self.plan_structure = self._services.director.tick
        self.current_plan_id = self._services.director.current_plan_id
        learning = self._services.learning
        self.submit_experience = learning.submit_experience
        self.submit_capability_update = learning.submit_capability_update
        self.submit_world_progress = learning.submit_world_progress
        self.submit_belief_update = learning.submit_belief_update
        self.submit_goal_update = learning.submit_goal_update
        self.submit_behavior_proposal = learning.submit_behavior_proposal
        social = self._services.social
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
        self.submit_entity_proposal = self._services.entities.submit_entity_proposal
        self.submit_definition_proposal = self._services.definitions.submit_definition_proposal
        self.submit_story_beat = self._services.story.submit_story_beat
        self.submit_world_change = self._services.world_changes.submit_world_change

    @property
    def attribute_schema(self) -> AttributeSchema:
        return self._rules.attribute_schema

    @property
    def conditions(self) -> ConditionEngine:
        return self._rules.conditions

    @property
    def effects(self) -> EffectPipeline:
        return self._rules.effects

    @property
    def rule_compiler(self) -> RuleCompiler:
        return self._rules.rule_compiler

    def player_wait(self, player_id: str, *, minutes: int = 1) -> dict[str, Any]:
        """Advance manual time, stopping when the player's current task ends."""

        if not self.player_state(str(player_id))["exists"]:
            return {"status": "rejected", "message": "player does not exist", "failed_check": "player_id"}
        result: dict[str, Any] = {}
        for _ in range(max(1, min(int(minutes), 480))):
            result = self.step()
            if not self.player_state(str(player_id))["active"]:
                break
        return result

    @staticmethod
    def _resolve_parameters(parameters: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
        """Resolve declarative ``context.*`` values without requiring a Platform instance."""

        return BehaviorExecutionService._resolve_parameters(parameters, state)

    def close(self) -> None:
        self._services.evolution.close()
        self.store.close()
