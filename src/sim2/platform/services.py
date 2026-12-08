from __future__ import annotations

from dataclasses import dataclass

from ..infra.storage.store import WorldStore
from .api_service import RuntimeApiService
from .authorization import AuthorizationService
from .behavior_intent import BehaviorIntentService
from .behavior_service import BehaviorExecutionService
from .configured_role_service import ConfiguredRoleService
from .contested import ContestedService
from .events import EventService
from .evolution_service import EvolutionService
from .memory.service import MemoryService
from .model_audit import ModelAuditService
from .projects import ProjectService
from .proposal_evaluation import WorldProposalEvaluator
from .residents import ResidentService
from .resources import ResourceLedger
from .rule_runtime import RuleConsumers, RuntimeRules
from .scheduling import SchedulingService
from ..infra.storage.snapshots import SnapshotRepository
from .structural_tasks import StructuralTaskService
from .targets import TargetResolver
from .view.compiler import AgentViewCompiler
from .wake_service import WakeService
from .world_tick_service import WorldTickService
from .action_effects import ActionEffects
from .action_information import ActionInformation
from .activity import ActivityService
from .definition_runtime import DefinitionService
from .director.planning import DirectorService
from .entity_proposals import EntityProposalService
from .learning import LearningService
from .social import SocialService
from .stagnation import StagnationService
from .story_runtime import StoryService
from .world_changes import WorldChangesService


@dataclass(frozen=True)
class PlatformServices:
    """Named runtime operations owned by the Platform composition root."""

    action_effects: ActionEffects
    action_information: ActionInformation
    activity: ActivityService
    api: RuntimeApiService
    authorization: AuthorizationService
    configured_roles: ConfiguredRoleService
    contested: ContestedService
    definitions: DefinitionService
    director: DirectorService
    entities: EntityProposalService
    events: EventService
    evolution: EvolutionService
    execution: BehaviorExecutionService
    intent: BehaviorIntentService
    learning: LearningService
    model_audit: ModelAuditService
    projects: ProjectService
    residents: ResidentService
    scheduling: SchedulingService
    social: SocialService
    stagnation: StagnationService
    story: StoryService
    structural_tasks: StructuralTaskService
    tick: WorldTickService
    world_changes: WorldChangesService


def build_platform_services(
    store: WorldStore,
    *,
    consumers: RuleConsumers,
    memory: MemoryService,
    proposal_evaluator: WorldProposalEvaluator,
    resources: ResourceLedger,
    rules: RuntimeRules,
    snapshots: SnapshotRepository,
    targets: TargetResolver,
    view: AgentViewCompiler,
    wakes: WakeService,
) -> PlatformServices:
    """Wire each service with the collaborators it calls."""

    projects = ProjectService(store, view=view)
    model_audit = ModelAuditService(store)
    scheduling = SchedulingService(store, targets=targets)
    events = EventService(store, projects=projects, wakes=wakes)
    contested = ContestedService(store, events=events, resources=resources, rules=rules, targets=targets)
    execution = BehaviorExecutionService(store, events=events, resources=resources, rules=rules, targets=targets)
    configured_roles = ConfiguredRoleService(store, events=events)
    api = RuntimeApiService(
        store,
        events=events,
        memory=memory,
        projects=projects,
        rules=rules,
        snapshots=snapshots,
        targets=targets,
        view=view,
    )
    definitions = DefinitionService(store, events=events, rules=rules, targets=targets, view=view)
    director = DirectorService(store, events=events, rules=rules)
    learning = LearningService(store, events=events, memory=memory)
    social = SocialService(store, events=events, rules=rules, targets=targets)
    stagnation = StagnationService(store, events=events, view=view)
    story = StoryService(store, events=events, targets=targets, view=view)
    world_changes = WorldChangesService(store, consumers=consumers, events=events, rules=rules, targets=targets)
    authorization = AuthorizationService(store, events=events, rules=rules, targets=targets)
    entities = EntityProposalService(
        store,
        definitions=definitions,
        events=events,
        resources=resources,
        targets=targets,
    )
    evolution = EvolutionService(
        store,
        consumers=consumers,
        events=events,
        memory=memory,
        rules=rules,
        scheduling=scheduling,
        social=social,
        wakes=wakes,
    )
    action_effects = ActionEffects(
        store, contested=contested, events=events, resources=resources,
        rules=rules, social=social, targets=targets, world_changes=world_changes,
    )
    action_information = ActionInformation(store, events=events, social=social)
    activity = ActivityService(
        store,
        action_effects=action_effects,
        action_information=action_information,
        events=events,
        execution=execution,
        projects=projects,
        resources=resources,
        rules=rules,
        social=social,
        story=story,
        targets=targets,
    )
    intent = BehaviorIntentService(
        store,
        authorization=authorization,
        contested=contested,
        events=events,
        execution=execution,
        projects=projects,
        rules=rules,
        targets=targets,
        view=view,
    )
    structural_tasks = StructuralTaskService(store, evolution=evolution, targets=targets)
    tick = WorldTickService(
        store,
        activity=activity,
        director=director,
        events=events,
        evolution=evolution,
        projects=projects,
        proposal_evaluator=proposal_evaluator,
        resources=resources,
        rules=rules,
        stagnation=stagnation,
        story=story,
    )
    residents = ResidentService(store, intent=intent, scheduling=scheduling, view=view)
    return PlatformServices(
        action_effects=action_effects,
        action_information=action_information,
        activity=activity,
        api=api,
        authorization=authorization,
        configured_roles=configured_roles,
        contested=contested,
        definitions=definitions,
        director=director,
        entities=entities,
        events=events,
        evolution=evolution,
        execution=execution,
        intent=intent,
        learning=learning,
        model_audit=model_audit,
        projects=projects,
        residents=residents,
        scheduling=scheduling,
        social=social,
        stagnation=stagnation,
        story=story,
        structural_tasks=structural_tasks,
        tick=tick,
        world_changes=world_changes,
    )
