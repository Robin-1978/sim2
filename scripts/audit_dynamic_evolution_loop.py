"""Run a long, world-neutral God → NPC → Story evolution loop.

The probe is a declarative temporary world, not a scenario package.  It has
one research source and one conserved public resource.  The real Agents must
create the next source or continuation from validated outcomes; the harness
never inserts a new story, Action, BT, or world fact after initialization.

    bash -ic 'source ~/.bashrc && python scripts/audit_dynamic_evolution_loop.py \
      --provider remote --rounds 10 --runtime-dir /tmp/sim2-evolution-loop'

By default the world also declares a stagnation window, and the harness passes
idle world time when the NPC has nothing to do, so a quiet world is woken the
way it is in play.  ``--no-fallback`` runs the control that tests only the
event-driven loop, where one ``wait`` from God can end the evolution.
"""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path
from typing import Any
from uuid import uuid4

import yaml

from sim2.bridge.director import run_director_turn
from sim2.agents.session import AgentTurn
from sim2.bridge.agent import AgentBridge
from sim2.platform.instances.service import create_instance_from_template
from sim2.infra.models.config import LLMConfig
from sim2.infra.models.gateway import LLMRouter
from sim2.platform.runtime import Platform


# A source God creates yields (stages x research_required) research outcomes and
# must reach the next threshold wake: in real runs a source with one outcome never
# woke God again.  Every wake that lets God create a source states the threshold.
SYNTHESIS_COUNT = 2
OUTCOME_NOTE = (
    f" The new source must yield at least {SYNTHESIS_COUNT} verified research outcomes (its number of stages times its "
    f"research_required must be at least {SYNTHESIS_COUNT}) because this world wakes you again only after "
    f"{SYNTHESIS_COUNT} verified research outcomes. Each research_discoveries entry must be "
    f"{{id?, fact: 'a readable sentence'}}; a bare identifier is rejected."
)


def _relay_tool_grants(role: str) -> dict:
    from sim2.platform.instances.service import load_yaml
    from worlds import world_path

    declared = load_yaml(world_path("aster_relay"), "evolution.yaml", {})["agent_roles"][role]
    grants = {name: declared[name] for name in ("tools", "world_read_tools", "task_tools", "source_policy", "allow_multiple_submissions") if name in declared}
    if runtime := declared.get("task_runtime"):
        grants["task_runtime"] = {
            task: {key: value for key, value in options.items() if key != "every"}
            for task, options in runtime.items()
        }
    return grants


def _probe_template(*, fallback: bool = True, director: bool = False) -> dict[str, Any]:
    """Return a small declarative world with unrelated, non-village content.

    With ``fallback`` the world also declares a stagnation window and the God
    wake that goes with it.  Without it (the control) the world is woken only
    by event counts, so one ``wait`` ends its evolution.
    """

    template: dict[str, Any] = {
        "template_version": "evolution-probe-1",
        "world": {
            "id": "evolution_probe",
            "title": "Aster Relay",
            "premise": "A relay station must learn how to preserve power while its archive reveals new routes.",
            "genre": "science_fiction",
            "properties": {"energy_reserve": 0, "relay_stability": 0.45},
            "random_seed": 6021,
            "calendar": {"minutes_per_day": 1440, "day_phases": [{"id": "shift", "start_minute": 360, "end_minute": 1200}, {"id": "quiet", "start_minute": 1200, "end_minute": 360}]},
            "world_clock": {"start_day": 1, "start_minute": 480, "season": "ion_storm"},
        },
        "attributes": [
            {"id": "integrity", "kind": "state", "label": "Integrity", "unit": "%", "min": 0, "max": 100, "default": 90, "vital": True, "cost_mode": "decrease", "prompt": "Higher means the operator is physically well."},
            {"id": "charge", "kind": "state", "label": "Charge", "unit": "%", "min": 0, "max": 100, "default": 90, "capacity": True, "cost_mode": "decrease", "prompt": "Higher means more short-term operating capacity."},
            {"id": "focus", "kind": "need", "label": "Focus", "unit": "points", "min": 0, "max": 100, "default": 70, "prompt": "Higher means the operator can sustain a meaningful technical task."},
        ],
        "locations": [
            {"id": "relay_lab", "name": "Relay Lab", "public": True, "safe": True, "tags": ["work", "archive"], "routes": ["storage_ring"]},
            {"id": "storage_ring", "name": "Storage Ring", "public": True, "safe": True, "tags": ["resource"], "routes": ["relay_lab"]},
        ],
        "objects": [
            {"id": "signal_archive", "type": "archive", "name": "Signal Archive", "initial_state": {"location_id": "relay_lab", "readable": True, "status": "partially_decoded"}, "research_required": 2, "research_discoveries": [{"id": "researched:signal_archive:route", "fact": "The archive encodes a route to an unregistered relay, but its second checksum is still unresolved."}]},
        ],
        "resources": [
            {"id": "energy_reserve", "type": "resource", "name": "Public Energy Reserve", "location_id": "relay_lab", "initial_state": {"location_id": "relay_lab", "quantity": 0}},
        ],
        "capabilities": [
            {"id": "research", "name": "Archive research", "description": "Turn repeated archive study into verified technical knowledge.", "uses": ["research_source"], "xp_rule": "one_verified_fact"},
            {"id": "stewardship", "name": "Power stewardship", "description": "Inspect and preserve the public energy reserve.", "uses": ["inspect_archive"], "xp_rule": "one_successful_inspection"},
        ],
        "actions": [
            {
                "id": "travel_to", "version": 1, "description": "Move along a configured route.", "parameters": {"location_id": "string"}, "preconditions": ["route.known", "actor.mobile", "destination.reachable"], "requires_destination": True, "completion": {"if_already_at_destination": True}, "duration": {"mode": "route_distance"}, "costs": {"reserve": {}, "per_minute": {"charge": 0.1}, "on_success": {}, "on_failure": {}, "refund": {}}, "success": {"condition": "actor.state.location_id == context.destination_id", "result": "arrived"}, "effects": [{"type": "location_set", "location_id": "context.location_id"}], "failure": {"condition": "actor.incapacitated", "result": "failed"}, "kind": "atomic", "executor": "effect_pipeline",
            },
            {
                "id": "research_source", "version": 1, "description": "Study one configured archive source.", "parameters": {"source_id": "string"}, "preconditions": ["actor.can_research", "research.new_fact_available"], "duration": {"minutes": 60}, "costs": {"reserve": {}, "per_minute": {"charge": 0.15}, "on_success": {}, "on_failure": {}, "refund": {}}, "effects": [{"type": "need_delta", "need": "focus", "delta": 0.5}], "progress": {"key": "research:{source_id}", "scope": "world", "amount": 1, "wake": ["story", "god"]}, "success": {"condition": "research.new_fact_found", "result": "research_completed"}, "failure": {"condition": "source.destroyed", "result": "failed"}, "kind": "atomic", "executor": "effect_pipeline",
            },
            {
                "id": "inspect_archive", "version": 1, "description": "Inspect the public reserve and archive console until the configured stability review threshold.", "parameters": {"object_id": "string"}, "preconditions": ["actor.can_stewardship", "world.relay_stability < 0.55"], "duration": {"minutes": 15}, "costs": {"reserve": {}, "per_minute": {"charge": 0.1}, "on_success": {}, "on_failure": {}, "refund": {}}, "effects": [{"type": "world_property_delta", "property": "relay_stability", "delta": 0.02, "maximum": 1.0}], "success": {"condition": "actor.alive", "result": "archive_inspected"}, "failure": {"condition": "actor.incapacitated", "result": "failed"}, "information": {"event_type": "archive.inspected", "summary": "The relay archive and public reserve were inspected.", "source_type": "inspection", "confidence": 0.85, "result": "archive_inspected", "record_object_discovery": False}, "kind": "atomic", "executor": "effect_pipeline",
            },
        ],
        "behavior_trees": [
            {"id": "study_source", "agent_label": "Study Configured Source", "summary": "Study Configured Source", "description": "Use the reusable research behavior on one visible source.", "no_op_travel_minutes": 0, "agent_parameters": {"source_id": {"type": "string", "required": True, "max_length": 120, "description": "Exact visible source name."}}, "entry_conditions": ["actor.can_research", "actor.alive"], "estimated_minutes": 61, "nodes": [{"type": "action", "action_id": "travel_to", "parameters": {"location_id": "context.source_location_id"}}, {"type": "action", "action_id": "research_source", "parameters": {"source_id": "context.source_id"}}], "success_results": ["research_completed"], "failure_results": ["failed", "interrupted"]},
            {"id": "inspect_archive", "agent_label": "Inspect Archive", "summary": "Inspect Archive", "entry_conditions": ["actor.can_stewardship", "actor.alive", "world.relay_stability < 0.55"], "estimated_minutes": 16, "nodes": [{"type": "action", "action_id": "travel_to", "parameters": {"location_id": "relay_lab"}}, {"type": "action", "action_id": "inspect_archive", "parameters": {"object_id": "signal_archive"}}], "success_results": ["archive_inspected"], "failure_results": ["failed", "interrupted"]},
        ],
        "agents": [
            {"id": "mira", "name": "Mira", "role": "relay_researcher", "ultimate_goal": "Keep the relay useful by turning verified archive facts into safer public systems.", "traits": {"curious": 0.9, "careful": 0.85}, "beliefs": [], "needs": {"focus": 70}, "capabilities": {"research": 0.95, "stewardship": 0.75}, "initial_bt_ids": ["study_source", "inspect_archive"], "research_targets": ["signal_archive"], "initial_state": {"location_id": "relay_lab", "status": "idle", "integrity": 100, "charge": 90}, "inventory": {"energy_cell": 2}},
        ],
        "rules": {
            "vital_attribute": "integrity", "capacity_attribute": "charge", "research_default_required": 2, "fallback_behavior_ids": ["study_source", "inspect_archive"],
            "needs": [{"id": "focus", "target": 75, "minimum": 0, "gamma": 1.3, "critical_threshold": 0.4, "critical_gain": 1.0}],
            "motivation_model": {"family": "hybrid_need_utility_appraisal", "no_fixed_hierarchy": True, "dimensions": ["safety_and_uncertainty", "competence", "meaning_and_goal_progress"]},
            "minute_effects": [{"id": "charge_recovery", "scope": "agent", "every_minutes": 1, "effect": {"type": "attribute_delta", "attribute": "charge", "delta": 0.05, "maximum": 100}}],
            "resource_entity_types": ["resource", "material"],
            "resource_property_projections": {"energy_reserve": "energy_reserve"},
            "world_rules": [
                {
                    "id": "relay_stability_review",
                    "condition": "world.relay_stability >= 0.55",
                    "effect": "relay.stability_review",
                    "event_type": "relay.stability_review",
                    "wake": ["god"],
                    "description": "Repeated archive inspections have raised relay stability enough to justify a new world-level review.",
                },
            ],
            "context_values": {},
            "decision_policy": {"wait_backoff_minutes": [5, 10, 20], "empty_catalog_retry_minutes": 15, "wake_events": ["definition.registered", "story.beat.activated"]},
            "capability_progression": {"research": {"minimum_completed_outcomes": 2, "max_delta": 0.08, "max_value": 1.0}, "stewardship": {"minimum_completed_outcomes": 2, "max_delta": 0.08, "max_value": 1.0}},
        },
        "evolution": {
            "agent_roles": {
                "agent_decision": {"profile": "decision", "objective": "Use nearby evidence to keep the relay operating.", **_relay_tool_grants("agent_decision")},
                "agent_reflection": {"profile": "reflection", "objective": "Learn from completed relay work.", **_relay_tool_grants("agent_reflection")},
                "director": {"profile": "planning", "objective": "Prioritize observed obstacles to operating the relay.", **_relay_tool_grants("director")},
                "god": {"profile": "structure", "evidence": {"chapter_notices": True, "relationship_receipts": True, "trigger_limit": 8}, "objective": "Supply usable relay capabilities justified by verified evidence.", **_relay_tool_grants("god")},
                "story": {"profile": "narrative", "evidence": {"chapter_notices": True}, "objective": "Connect verified relay outcomes into a continuing story.", **_relay_tool_grants("story")},
            },
            "wakes": [
                {"id": "research_synthesis", "on": ["research.progressed", "research.completed"], "for": "god", "count": SYNTHESIS_COUNT, "every": 1, "external": True, "tools": ["propose_entity", "propose_definition", "wait"], "purpose": "Two verified research work outcomes justify one new unanswered relay question or a concrete structure that lets the next study happen.", "result": "Create at most one genuinely new source or executable continuation when the accumulated evidence leaves a distinct unanswered question. If every current source is exhausted, derive a distinct causal dimension such as effect, risk, intervention, provenance, or application from the verified result and use a new novelty key; do not wait merely because the words overlap, and do not rename the same question. Otherwise wait." + OUTCOME_NOTE},
                {"id": "resource_safety", "on": "resource.safety_low", "for": "god", "count": 1, "every": 1, "external": True, "require_story_outcome": True, "tools": ["propose_definition", "wait"], "purpose": "The public energy reserve is below its floor and Mira carries a real source item.", "result": "Create one conserved supply Action and bound behavior when a real carried source exists; the behavior must include Travel to the target stock's location or expose resource_id/item_id as agent parameters, and must wake Story after execution. Never mint public stock."},
                {"id": "relay_stability_review", "on": "relay.stability_review", "for": "god", "count": 1, "every": 1, "external": True, "tools": ["propose_entity", "wait"], "purpose": "Repeated verified archive inspections have raised relay stability enough for a new world-level research question.", "result": "Create one genuinely new research source only if the stability evidence supports a distinct unanswered question; otherwise wait." + OUTCOME_NOTE},
                {"on": "research.completed", "for": "story"},
                {"on": "resource.replenished", "for": "story"},
                {"on": "entity.created", "for": "story"},
            ],
        },
        "story": {"emergent_source_event_types": ["research.completed", "resource.replenished", "entity.created"], "beats": []},
        "factions": [],
        "recipes": [],
        "player_template": {},
        "initial_events": [{"id": "probe_started", "type": "probe.started", "world_minute": 0, "payload": {"summary": "The Aster Relay evolution probe begins with one unresolved archive and a depleted public reserve."}}],
    }
    if director:
        evolution = template["evolution"]
        overlay = Path(__file__).resolve().parents[1] / "worlds" / "aster_relay" / "director_probe.yaml"
        evolution.update(yaml.safe_load(overlay.read_text(encoding="utf-8")))
    if fallback:
        evolution = template["evolution"]
        evolution["stagnation"] = {"window": "3h", "max_interval": "1d"}
        evolution["wakes"].append({
            "id": "god_on_stagnation", "on": "world.stagnation", "for": "god",
            "tools": ["query_history", "query_knowledge_gaps", "propose_entity", "propose_definition", "wait"],
            "purpose": "Mira gained no new executable option for a full window, so the relay may be repeating a closed loop.",
            "result": "Create one genuinely new research source or executable continuation that is reachable from her current state, or wait only when the diagnostics show none is justified.",
        })
    return template


def _summary(turn: AgentTurn | None) -> dict[str, Any] | None:
    if turn is None:
        return None
    response = turn.response or {}
    calls = []
    for item in list(response.get("tool_calls") or []):
        function = item.get("function") if isinstance(item, dict) else {}
        if not isinstance(function, dict):
            continue
        arguments = function.get("arguments") or {}
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError:
                pass
        calls.append({"name": function.get("name"), "arguments": arguments})
    return {"role": turn.role, "task_type": turn.task_type, "status": turn.result.get("status"), "failed_check": turn.result.get("failed_check"), "reason": turn.result.get("reason"), "iterations": turn.iterations, "calls": calls, "prompt_chars": len(turn.prompt_history[0]) if turn.prompt_history else 0}


def _ready(platform: Platform, *, role: str, task_prefix: str | None = None) -> dict[str, Any] | None:
    tasks = [item for item in platform.ready_evolution_tasks() if item.get("role") == role and (not task_prefix or str(item.get("task_type", "")).startswith(task_prefix))]
    return max(tasks, key=lambda item: int(item.get("task_id", "0").split(":")[-1]) if str(item.get("task_id", "").split(":")[-1]).isdigit() else 0, default=None)


def _pending_structural_tasks(platform: Platform) -> list[dict[str, Any]]:
    """Return ready Story/God work that can continue the causal loop.

    A task can become ready in the same round as the final NPC outcome.  The
    audit must not call that state absorbing merely because the requested
    round window ended before the next consumer turn was run.
    """

    return [
        item for item in platform.ready_evolution_tasks()
        if str(item.get("role") or "") in {"story", "god"}
    ]


# World minutes one idle stretch may pass: the template's stagnation signal
# repeats at most once a day, so two days always include another signal.
IDLE_LIMIT_MINUTES = 2880


def _advance_idle(platform: Platform, limit_minutes: int = IDLE_LIMIT_MINUTES) -> bool:
    """Pass world time until Story or God work is queued; say whether any appeared.

    A character with no executable option leaves the world quiet.  In play the
    clock keeps running and the derived stagnation signal asks God again; the
    harness passes the same time instead of ending the run.
    """

    for _ in range(max(0, int(limit_minutes))):
        if _pending_structural_tasks(platform):
            return True
        platform.step()
    return bool(_pending_structural_tasks(platform))


def _can_continue(platform: Platform, npc: dict[str, Any], *, fallback: bool) -> bool:
    """Whether another round can run after the NPC turn.

    A provider failure always ends the run.  An NPC with nothing to do ends it
    too, unless the world declares a fallback: then idle time passes until
    work appears.  The control (no fallback) ends there, which is the
    absorbing state it exists to show.
    """

    status = npc.get("status")
    if status == "provider_failure":
        return False
    if status == "no_npc_behavior":
        return fallback and _advance_idle(platform)
    return True


def _run_task(platform: Platform, provider: Any, task: dict[str, Any]) -> AgentTurn:
    turn = AgentBridge(platform, provider).run(role=str(task["role"]), actor_id=str(task.get("actor_id") or task["role"]), task_type=str(task["task_type"]), source_event_id=task.get("source_event_id"), source_events=task.get("source_events") or [])
    if turn.result.get("status") in {"accepted", "wait"}:
        platform.complete_evolution_task(str(task["task_id"]))
    return turn


def _complete_behavior(platform: Platform, behavior_id: str, provider: Any, rounds: list[dict[str, Any]]) -> dict[str, Any]:
    decision = AgentBridge(platform, provider).run(role="agent_decision", actor_id="mira", task_type="agent_plan_selection")
    if decision.result.get("status") != "accepted":
        return {
            "decision": _summary(decision),
            "status": "provider_failure" if decision.result.get("failed_check") == "llm_response" else "no_npc_behavior",
            "failed_check": decision.result.get("failed_check"),
        }
    behavior_ref = str(decision.result.get("behavior_ref") or "")
    if behavior_id and behavior_ref and behavior_ref.casefold() != f"behavior:{behavior_id}".casefold():
        # The decision is authoritative; the expected source is recorded only
        # for audit, so a model may choose an inspect action instead.
        behavior_id = behavior_ref.removeprefix("behavior:")
    started = decision.result
    for _ in range(int(started.get("remaining_minutes", 1)) + 3):
        platform.step()
    return {"decision": _summary(decision), "status": "completed", "behavior": behavior_id, "remaining_minutes": started.get("remaining_minutes"), "last_outcome": platform.store.repositories.entities.get_agent("mira").get("initial_state", {}).get("last_outcome")}


STALL_WINDOW = 3


def _made_progress(row: dict[str, Any]) -> bool:
    """Whether a round added an object, Action, BT, or accepted Story beat."""

    if row.get("new_objects") or row.get("registered_actions") or row.get("registered_behaviors"):
        return True
    return any(isinstance(story, dict) and story.get("status") == "accepted" for story in row.get("story") or [])


def _stalled_tail(rows: list[dict[str, Any]], window: int = STALL_WINDOW) -> bool:
    return len(rows) >= window and not any(_made_progress(row) for row in rows[-window:])


def _quality_flags(
    rows: list[dict[str, Any]],
    *,
    requested_rounds: int,
    turn_failures: list[str],
    pending_structural_tasks: list[dict[str, Any]],
) -> list[str]:
    """Return the reasons a finished run is not a pass.

    A model-backed evolution probe is a quality gate, not a transport smoke
    test.  The last ``STALL_WINDOW`` rounds must add an object, Action, BT, or
    accepted Story beat whatever the NPC chose: a waiting round carries no
    ``choice`` argument, and alternating between two inspections is as
    absorbing as repeating one.  The judgement is deferred while Story or God
    work is still queued, because the window may have ended before the next
    consumer turn ran, and skipped after a failed turn, which is reported on
    its own.
    """

    flags: list[str] = []
    if not turn_failures and not pending_structural_tasks and _stalled_tail(rows):
        flags.append("absorbing_state:three_rounds_without_structural_or_story_progress")
    if len(rows) != requested_rounds:
        flags.append(f"incomplete_rounds:{len(rows)}/{requested_rounds}")
    flags.extend(dict.fromkeys(turn_failures))
    return flags


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", default="remote")
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--runtime-dir", default=None)
    parser.add_argument("--max-completion-tokens", type=int, default=None)
    parser.add_argument(
        "--no-fallback",
        action="store_true",
        help="control run: no stagnation window and no idle time, so only the event-driven loop is tested",
    )
    parser.add_argument(
        "--director",
        action="store_true",
        help="add a Director cadence and a generic god_structural contract to the probe template",
    )
    parser.add_argument(
        "--director-llm",
        action="store_true",
        help="use the separately configured director role to choose the first structural target",
    )
    args = parser.parse_args()
    fallback = not args.no_fallback
    director = bool(args.director or args.director_llm)

    router = LLMRouter(LLMConfig.load())
    providers = {
        role: router.new_provider_for_name(args.provider, max_completion_tokens=args.max_completion_tokens, role=role)
        for role in ("agent_decision", "god", "story")
    }
    if args.director_llm:
        providers["director"] = router.new_provider_for_name(args.provider, max_completion_tokens=args.max_completion_tokens, role="director")
    temporary = tempfile.TemporaryDirectory(prefix="sim2-evolution-probe-") if args.runtime_dir is None else None
    runtime_root = Path(args.runtime_dir) if args.runtime_dir else Path(temporary.name)
    instance_id = f"evolution-probe-{uuid4().hex[:8]}"
    db_path = create_instance_from_template(_probe_template(fallback=fallback, director=director), instance_id, runtime_root)
    platform = Platform(db_path)
    log_path = runtime_root / "evolution-audit.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with platform.store.transaction():
            platform._services["events"].publish(
                "resource.safety_low",
                None,
                1,
                {"resource_id": "energy_reserve", "quantity": 0, "minimum_reserve": 1, "summary": "公共能源储备为零，Mira 携带的 energy_cell 可作为真实补给来源。"},
                wake="configured",
            )
        director_plan: dict[str, Any] | None = None
        if args.director_llm:
            director_plan = run_director_turn(platform, providers["director"], 5)
            if director_plan is None:
                with platform.store.transaction():
                    director_plan = platform._services["director"].tick(5)
            print(json.dumps({"director_plan": director_plan}, ensure_ascii=False, default=str), flush=True)
        rows: list[dict[str, Any]] = []
        turn_failures: list[str] = []
        for round_no in range(1, max(1, args.rounds) + 1):
            before_entity_ids = {
                str(row["id"])
                for row in platform.store.connection.execute("SELECT id FROM entity").fetchall()
            }
            before_action_ids = {str(item.get("id")) for item in platform.store.repositories.entities.get_definitions("action_def")}
            before_behavior_ids = {str(item.get("id")) for item in platform.store.repositories.entities.get_definitions("bt_def")}
            god_turn = None
            story_turns: list[AgentTurn] = []
            # Select the oldest ready configured God task.  The probe must
            # exercise the world's declared wake graph; selecting a named
            # event group here would make a different configured continuation
            # invisible and falsely report an absorbing state.
            god_task = _ready(platform, role="god", task_prefix="god_structural") or _ready(
                platform,
                role="god",
                task_prefix="event_group:resource_safety" if round_no == 1 else None,
            )
            if god_task:
                god_turn = _run_task(platform, providers["god"], god_task)
                if god_turn.result.get("status") == "rejected":
                    turn_failures.append(f"god:{god_turn.result.get('failed_check') or 'rejected'}")
            behavior_id = str((god_turn.result if god_turn else {}).get("bound_behavior_id") or "")
            npc = _complete_behavior(platform, behavior_id, providers["agent_decision"], rows)
            npc_decision = (npc.get("decision") or {}) if isinstance(npc, dict) else {}
            if npc.get("status") == "provider_failure" or npc_decision.get("status") == "rejected":
                turn_failures.append(f"agent_decision:{npc_decision.get('failed_check') or 'rejected'}")
            story_tasks = [item for item in platform.ready_evolution_tasks() if item.get("role") == "story"]
            for task in story_tasks[:3]:
                story_turn = _run_task(platform, providers["story"], task)
                story_turns.append(story_turn)
                if story_turn.result.get("status") == "rejected":
                    turn_failures.append(f"story:{story_turn.result.get('failed_check') or 'rejected'}")
            new_entities = []
            for entity_id in sorted(
                {
                    str(row["id"])
                    for row in platform.store.connection.execute("SELECT id FROM entity").fetchall()
                }
                - before_entity_ids
            ):
                entity = platform.store.repositories.entities.get_entity(entity_id)
                new_entities.append({"id": entity_id, "name": entity.get("name"), "type": entity.get("entity_type"), "state": entity.get("initial_state", {})})
            row = {"round": round_no, "world_minute": int(platform.store.repositories.metadata.get("world_minute", 0)), "god": _summary(god_turn), "npc": npc, "story": [_summary(turn) for turn in story_turns], "new_objects": new_entities, "registered_actions": [item.get("name") for item in platform.store.repositories.entities.get_definitions("action_def") if str(item.get("id")) not in before_action_ids], "registered_behaviors": [item.get("agent_label") for item in platform.store.repositories.entities.get_definitions("bt_def") if str(item.get("id")) not in before_behavior_ids], "energy_reserve": platform.store.repositories.entities.get_entity("energy_reserve").get("initial_state", {}).get("quantity"), "inventory": platform.store.repositories.entities.get_agent("mira").get("inventory", {}), "story_state": platform.store.repositories.metadata.get("story_state", {})}
            rows.append(row)
            with log_path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            print(json.dumps(row, ensure_ascii=False, default=str), flush=True)
            if not _can_continue(platform, npc, fallback=fallback):
                break
            # Every subsequent round is driven by the actual previous result.
            # Ready God work is selected from the configured wake graph on the
            # next iteration; the harness never assumes which event family is
            # responsible for the continuation.
        pending_structural_tasks = _pending_structural_tasks(platform)
        requested_rounds = max(1, int(args.rounds))
        quality_flags = _quality_flags(
            rows,
            requested_rounds=requested_rounds,
            turn_failures=turn_failures,
            pending_structural_tasks=pending_structural_tasks,
        )
        summary = {
            "status": "passed" if not quality_flags else "failed",
            "fallback": fallback,
            "flags": quality_flags,
            "rounds": len(rows),
            "requested_rounds": requested_rounds,
            "pending_structural_tasks": [
                {"task_id": item.get("task_id"), "role": item.get("role"), "task_type": item.get("task_type")}
                for item in pending_structural_tasks
            ],
            "director_plan": director_plan,
        }
        with (runtime_root / "evolution-audit-summary.json").open("w", encoding="utf-8") as stream:
            json.dump(summary, stream, ensure_ascii=False, indent=2)
        print(json.dumps({"audit": summary}, ensure_ascii=False), flush=True)
        if quality_flags:
            return 2
        return 0
    finally:
        platform.close()
        if temporary is not None:
            temporary.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
