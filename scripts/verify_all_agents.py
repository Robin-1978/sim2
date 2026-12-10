"""Exercise all six Agent roles against observable outcomes in isolated saves.

Run with credentials loaded: python scripts/verify_all_agents.py --provider remote
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from collections import Counter
from contextlib import closing, nullcontext
from functools import partial
from pathlib import Path

from sim2.bridge.simulation.runner import run_simulation
from sim2.world.behavior.controllers import controller_mode
from sim2.agents.session import AgentTurn
from sim2.platform.instances.service import create_instance, create_instance_from_template
from sim2.platform.runtime import Platform
from sim2.bridge.prompts.formatting import memory_line
from sim2.world_builder import WorldBuilderError, WorldBuilderService
from sim2.world_builder.service import TemplateValidation
from worlds import world_path

if __package__:
    from .audit_gate_town import plan_snapshots
    from .verify_gate_town_agents import trial
else:
    from audit_gate_town import plan_snapshots
    from verify_gate_town_agents import trial


def observe_reflection_handoff(handoffs: list[dict], turn: AgentTurn, actor: str, minute: int) -> None:
    """Check a lesson once, in the first subsequent model-backed planning prompt for its author."""
    memory_id = turn.result.get("memory_id")
    if turn.role == "agent_reflection" and memory_id:
        handoffs.append({"actor": actor, "task": turn.task_type, "memory_id": memory_id,
                         "written_minute": minute, "next_decision_minute": None, "in_prompt": None})
    if turn.task_type != "agent_plan_selection" or not turn.prompt_history:
        return
    visible = {m["id"]: m for m in turn.initial_context.get("memories", []) if "id" in m}
    for handoff in handoffs:
        if handoff["actor"] == actor and handoff["next_decision_minute"] is None:
            memory = visible.get(handoff["memory_id"])
            handoff["next_decision_minute"] = minute
            handoff["in_prompt"] = memory is not None and memory_line(memory) in turn.prompt_history[0]


def reflection_handoff_summary(handoffs: list[dict]) -> dict:
    visible = sum(row["in_prompt"] is True for row in handoffs)
    missing = sum(row["in_prompt"] is False for row in handoffs)
    pending = len(handoffs) - visible - missing
    if missing:
        status = "missing_from_prompt"
    elif visible:
        status = "observed"
    elif pending:
        status = "awaiting_next_decision"
    else:
        status = "no_lessons_recorded"
    return {"status": status, "visible": visible, "missing": missing, "pending": pending}


def resident_day(root: Path, provider: str, *, days: int = 3) -> dict:
    with closing(Platform(create_instance(world_path("gate_town"), "day", root))) as platform:
        expected = {agent["id"] for agent in platform.store.repositories.entities.list_agents()
                    if controller_mode(agent) == "llm"}
        turns = Counter()
        checks = Counter()
        handoffs = []

        def observe(turn, actor):
            turns[(turn.role, actor, turn.result.get("status"))] += 1
            observe_reflection_handoff(handoffs, turn, actor, platform.store.repositories.metadata.world_minute())
            for step in turn.transcript:
                result = step.get("result") or {}
                if result.get("status") == "rejected":
                    checks[result.get("failed_check", "unknown")] += 1

        report = run_simulation(platform, 1440 * days, provider_name=provider, turn_observer=observe)
        rows = platform.store.connection.execute("""
            SELECT e.actor_id, COUNT(*) AS starts, COUNT(l.call_id) AS linked
            FROM event_log e LEFT JOIN llm_call l
                ON l.call_id=json_extract(e.data_json,'$.decision.model_call_id')
                AND l.actor_id=e.actor_id AND l.role='agent_decision' AND l.status='response'
            WHERE e.event_type='behavior.started' GROUP BY e.actor_id
        """)
        starts = {row["actor_id"]: (row["starts"], row["linked"]) for row in rows if row["actor_id"] in expected}
        completions = dict(platform.store.connection.execute("""
            SELECT actor_id, COUNT(*) FROM event_log WHERE event_type='behavior.completed' GROUP BY actor_id
        """))
        result = {"usage": platform.store.repositories.llm.llm_cache_metrics(), "minute": report.end_minute, "rejected_turns": report.rejected_turns, "llm_errors": report.llm_errors,
                  "turns": [{"role": role, "actor": actor, "status": status, "count": n}
                            for (role, actor, status), n in sorted(turns.items())],
                  "intermediate_checks": dict(checks), "residents": {
                      actor: {"starts": starts.get(actor, (0, 0))[0], "linked": starts.get(actor, (0, 0))[1],
                              "completed": completions.get(actor, 0)} for actor in sorted(expected)}}
        result["reflection_handoffs"] = handoffs
        handoff = result["reflection_handoff"] = reflection_handoff_summary(handoffs)
        result["passed"] = handoff["status"] == "observed"
        result["director_plans"] = {key: plan.get("status") for key, plan in plan_snapshots(platform.store).items()}
        result["director_errors"] = report.director_errors
        if (report.end_minute != 1440 * days or report.rejected_turns or report.llm_errors
                or report.director_errors or not expected
                or any(not row["completed"] or not row["starts"] or row["starts"] != row["linked"]
                       for row in result["residents"].values())):
            raise ValueError(result)
        return result


def world_builder(root: Path, provider: str) -> dict:
    from sim2.world_builder import load_authoring_router

    router = load_authoring_router()
    builder = router.new_provider_for_name(provider, role="world_builder")
    complete = builder.complete_json
    prompts = []

    def observe(*, system, context, tools=None, messages=None):
        prompts.append((context, [tool["function"]["name"] for tool in tools or ()]))
        return complete(system=system, context=context, tools=tools, messages=messages)

    builder.complete_json = observe
    draft = WorldBuilderService(builder).build(
        "设计一个潮汐测量站。测量员从记录室出发，去测台观测后回记录室登记。"
        "每完成一轮，整数世界属性 observation_count 增加 1。开局自动运行。"
        "这个世界无需运行时模型角色。让测量员使用 bt controller，并明确配置执行完整循环的 routine_bt_id。",
        opening_check={"property": "observation_count", "direction": "increase"},
    )
    if (draft.template.get("evolution") or {}).get("agent_roles"):
        raise ValueError("The generated opening must run without model roles")
    db = create_instance_from_template(draft.template, "station", root)
    with closing(Platform(db)) as platform:
        before = platform.store.repositories.metadata.get("world_properties").get("observation_count")
        if not isinstance(before, (int, float)):
            raise ValueError("Generated station has no observation_count")
        report = run_simulation(platform, 120, providers={})
        after = platform.store.repositories.metadata.get("world_properties")["observation_count"]
        events = platform.store.repositories.events
        completed = events.recent_events_by_types(["behavior.completed"], limit=1)
        if after <= before or not completed or report.llm_errors or report.rejected_turns:
            raise ValueError(f"Generated station did not operate correctly: {before=} {after=} {report.rejected_turns=}")
        inverted = TemplateValidation({"property": "observation_count", "direction": "decrease"}).validate(draft.template)
        quality = {
            "input": {"brief_identifies_opening_goal": "Current objective:" in prompts[0][0]
                          and '"property": "observation_count", "direction": "increase"' in prompts[0][0],
                      "validation_then_submission_tools": prompts[0][1] == ["validate_world_template"]
                          and prompts[-1][1] == ["submit_world_template"]},
            "output": {"validated_submission": any(step.get("name") == "submit_world_template" and step["result"].get("status") == "accepted"
                                                   for step in draft.transcript)},
            "outcome": {"actual_count_increase": after > before,
                        "same_template_fails_opposite_goal": any("must decrease" in error for error in inverted["errors"])},
        }
        return {"passed": all(value for checks in quality.values() for value in checks.values()), "quality": quality,
                "iterations": draft.iterations, "usage": draft.usage, "initial_count": before, "final_count": after,
                "completed_event": completed[0]["event_id"]}


def evolution(root: Path, provider: str) -> dict:
    cmd = [sys.executable, str(Path(__file__).with_name("verify_dynamic_evolution.py")),
           "--provider", provider, "--runtime-dir", str(root)]
    result = json.loads(subprocess.check_output(cmd, text=True))
    return {key: result[key] for key in ("pool_before", "pool_after", "carried_water_after", "context_audit")}


def automatic_growth(root: Path, provider: str, *, minutes: int = 360, chunk_minutes: int = 30) -> dict:
    cmd = [sys.executable, str(Path(__file__).with_name("verify_automatic_growth.py")),
           "--provider", provider, "--minutes", str(minutes), "--chunk-minutes", str(chunk_minutes), "--runtime-dir", str(root)]
    progress = root / "progress.jsonl"
    report = {}
    with progress.open("w", encoding="utf-8") as output, subprocess.Popen(cmd, text=True, stdout=subprocess.PIPE) as run:
        for line in run.stdout:
            output.write(line)
            output.flush()
            report = json.loads(line)
        run.wait()
    if "status" not in report:
        raise ValueError({"exit": run.returncode, "world_minute": report.get("world_minute"), "progress": str(progress)})
    if run.returncode or report.get("status") != "passed" or report.get("rejected_sessions"):
        raise ValueError({"flags": report.get("flags"), "rejected_sessions": report.get("rejected_sessions")})
    return {key: report[key] for key in ("world_minute", "plans_opened", "plans_completed", "structural_units",
                                          "new_behaviors_executed", "story_beats")}


def main() -> int:
    cases = {"residents": resident_day, "commission": trial, "evolution": evolution, "builder": world_builder,
             "automatic": automatic_growth}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", default="remote")
    parser.add_argument("--case", choices=cases)
    parser.add_argument("--resident-days", type=int, default=3, help="Duration of the residents case. The first scheduled reflection occurs after two days.")
    parser.add_argument("--automatic-minutes", type=int, default=360)
    parser.add_argument("--automatic-chunk-minutes", type=int, default=30)
    parser.add_argument("--runtime-dir", type=Path, help="Keep independent probe saves for inspection")
    args = parser.parse_args()
    if args.resident_days < 1:
        parser.error("--resident-days must be positive")
    if min(args.automatic_minutes, args.automatic_chunk_minutes) < 1:
        parser.error("automatic duration and reporting interval must be positive")
    cases["residents"] = partial(resident_day, days=args.resident_days)
    cases["automatic"] = partial(automatic_growth, minutes=args.automatic_minutes, chunk_minutes=args.automatic_chunk_minutes)
    failures = 0
    for name, run in cases.items():
        if args.case and args.case != name:
            continue
        if args.runtime_dir:
            args.runtime_dir.mkdir(parents=True, exist_ok=True)
        directory_context = (nullcontext(tempfile.mkdtemp(prefix=f"{name}-", dir=args.runtime_dir))
                             if args.runtime_dir else tempfile.TemporaryDirectory(prefix=f"sim2-{name}-"))
        with directory_context as directory:
            try:
                result = run(Path(directory), args.provider)
            except Exception as exc:
                if isinstance(exc, WorldBuilderError):
                    checks = [step["result"] for step in exc.transcript if step["step"] == "tool"]
                    print(json.dumps({"builder_validation": checks, "usage": exc.usage}, ensure_ascii=False))
                failures += 1
                print(json.dumps({"case": name, "failed": str(exc)}, ensure_ascii=False), flush=True)
            else:
                passed = result.get("passed", True)
                failures += not passed
                print(json.dumps({"case": name, "passed": passed, "result": result}, ensure_ascii=False), flush=True)
    return int(failures > 0)


if __name__ == "__main__":
    raise SystemExit(main())
