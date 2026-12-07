"""Exercise a commissioned trial in fresh Gate Town saves with real providers."""
import argparse
import json
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Any

from sim2.agents.agenda import run_agenda_turn
from sim2.agents.engine import AgentEngine
from sim2.api.service import ControlService
from sim2.platform.instances.service import create_instance
from sim2.infra.models.gateway import LLMRouter
from sim2.agents.prompts.renderer import render_context_with_metrics
from sim2.world.agent_policies import task_text
from worlds import world_path


def require(condition: Any, stage: str) -> None:
    if not condition:
        raise ValueError(stage)


def trial(root: Path, provider: str) -> dict[str, dict]:
    router = LLMRouter.from_default_config()
    db = create_instance(world_path("gate_town"), "trial", root)
    master = "workshop_master"
    with closing(ControlService(db)) as town:
        platform = town.platform
        repo = platform.store.repositories

        def finish(actor: str) -> None:
            for _ in range(150):
                state = repo.entities.get_agent(actor)["initial_state"]
                if not state.get("active_behavior_id"):
                    require(state["last_platform_result"]["status"] == "completed", "behavior outcome")
                    return
                platform.step()
            raise ValueError("behavior timeout")

        def ask(role: str, actor: str, task: str, event: int) -> dict:
            engine = AgentEngine(platform, router.new_provider_for_name(provider, role=role))
            result = engine.run(role=role, actor_id=actor, task_type=task, source_event_id=event).result
            require(result.get("status") == "accepted", f"{role}: {result.get('failed_check') or result.get('status')}")
            return result

        town.enter_player("hero", "entrepreneur", "旅人")
        funded = town.player_act({"player_id": "hero", "behavior_ref": "behavior:sponsor_thermal_trial", "parameters": {}})
        require(funded["status"] == "accepted", "commission")
        finish("hero")
        funding, = repo.events.recent_events_by_types(["town.thermal_trial_funded"])
        with platform.store.transaction():
            repo.metadata.set("world_minute", 480)
        director = router.new_provider_for_name(provider, role="director")
        review = run_agenda_turn(platform, director, 480)
        issues = repo.metadata.get("director_agenda", {}).get("issues", {})
        watched = [issue_id for issue_id in (review or {}).get("agenda_opened", [])
                   if any(watch.get("event") == "town.thermal_knowledge"
                          for watch in issues.get(issue_id, {}).get("observations", []))]
        require(watched, "director did not open an issue watching the funded trial")
        decision = ask("agent_decision", master, "event:town.thermal_trial_funded", funding["event_id"])
        require(decision.get("behavior_ref") == "behavior:run_thermal_trial", "resident decision")
        finish(master)
        outcome, = repo.events.recent_events_by_types(["town.thermal_knowledge"])
        event = outcome["event_id"]
        review_minute = max(540, repo.metadata.world_minute())
        resolved = False
        for minute in range(review_minute, review_minute + 180, 60):
            with platform.store.transaction():
                repo.metadata.set("world_minute", minute)
            platform.plan_structure(minute)
            run_agenda_turn(platform, director, minute)
            issues = repo.metadata.get("director_agenda", {}).get("issues", {})
            resolved = any(issues[key]["status"] == "resolved" and event in issues[key].get("receipt_ids", []) for key in watched)
            if resolved:
                break
        require(resolved, "director did not resolve the issue from the trial receipt within three reviews")
        reflection = ask("agent_reflection", master, "daily_reflection", event)
        require(reflection.get("memory_id"), "resident memory")
        memories = repo.events.recent_events_by_types(["memory.experience_recorded"], actor_id=master)
        require(any(item.get("memory_id") == reflection["memory_id"] for item in memories), "persisted memory")
        previous_calls = platform.store.connection.execute("SELECT COUNT(*) FROM llm_call").fetchone()[0]
        repeated = AgentEngine(platform, router.new_provider_for_name(provider, role="agent_reflection")).run(
            role="agent_reflection", actor_id=master, task_type="daily_reflection", source_event_id=event,
        )
        require(repeated.result.get("status") == "wait" and not repeated.iterations, "repeated reflection")
        require(platform.store.connection.execute("SELECT COUNT(*) FROM llm_call").fetchone()[0] == previous_calls,
                "repeated evidence triggered a new model request")
        ask("story", "story", "event:town.thermal_knowledge", event)
        beats = repo.events.recent_events_by_types(["story.beat.activated"])
        chapter = next((beat for beat in beats if beat.get("source_event_id") == event), None)
        require(chapter, "chapter source")
        decision_view = platform.view.build_decision_view(master, role="agent_decision")
        recalled = next((memory for memory in decision_view["memories"] if memory.get("id") == reflection["memory_id"]), {})
        prompt, _ = render_context_with_metrics(decision_view, task_text("agent_decision", "agent_plan_selection"),
                                                protect_required=True)
        require(recalled.get("summary") and recalled["summary"][:20] in prompt, "experience in next decision")
        for actor in chapter["audience"]:
            audience_view = platform.view.build_decision_view(actor, role="agent_decision")
            require(any(beat.get("beat_id") == chapter["beat_id"] for beat in audience_view["active_story_beats"]),
                    "chapter missing from audience decision")

        rows = platform.store.connection.execute(
            "SELECT role, COUNT(*) AS calls, SUM(prompt_tokens) AS input_tokens, "
            "SUM(completion_tokens) AS output_tokens, SUM(cached_tokens) AS cached_tokens, "
            "SUM(CASE WHEN cached_tokens IS NOT NULL THEN prompt_tokens END) AS measured_input_tokens, "
            "MAX(iteration) AS max_iteration FROM llm_call GROUP BY role"
        )
        return {row["role"]: {key: row[key] for key in ("calls", "input_tokens", "output_tokens", "cached_tokens", "measured_input_tokens", "max_iteration")} for row in rows}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", default="remote")
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")
    passed = 0
    for run in range(1, args.runs + 1):
        with tempfile.TemporaryDirectory() as directory:
            try:
                usage = trial(Path(directory), args.provider)
            except ValueError as error:
                print(json.dumps({"run": run, "failed": str(error)}), flush=True)
            else:
                passed += 1
                print(json.dumps({"run": run, "passed": True, "model_usage": usage}), flush=True)
    print(json.dumps({"passed": passed, "runs": args.runs}))
    return int(passed != args.runs)


if __name__ == "__main__":
    raise SystemExit(main())
