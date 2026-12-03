"""Exercise a commissioned trial in fresh Gate Town saves with real providers."""
import argparse
import json
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Any

from sim2.agents.engine import AgentEngine
from sim2.api.service import ControlService
from sim2.bootstrap.service import create_instance
from sim2.llm.gateway import LLMRouter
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
        plan = platform.plan_structure_with_provider(router.new_provider_for_name(provider, role="director"), 480)
        require(plan and plan.get("observe", {}).get("event") == "town.thermal_knowledge", "director plan")
        decision = ask("agent_decision", master, "event:town.thermal_trial_funded", funding["event_id"])
        require(decision.get("behavior_ref") == "behavior:run_thermal_trial", "resident decision")
        finish(master)
        outcome, = repo.events.recent_events_by_types(["town.thermal_knowledge"])
        event = outcome["event_id"]
        platform.plan_structure(960)
        require(repo.metadata.get("last_completed_season_plan", {}).get("outcome_event_id") == event, "plan closure")
        reflection = ask("agent_reflection", master, "daily_reflection", event)
        require(reflection.get("memory_id"), "resident memory")
        memories = repo.events.recent_events_by_types(["memory.experience_recorded"], actor_id=master)
        require(any(item.get("memory_id") == reflection["memory_id"] for item in memories), "persisted memory")
        ask("story", "story", "event:town.thermal_knowledge", event)
        beats = repo.events.recent_events_by_types(["story.beat.activated"])
        require(any(beat.get("source_event_id") == event for beat in beats), "chapter source")
        rows = platform.store.connection.execute(
            "SELECT role, COUNT(*) AS calls, SUM(prompt_tokens) AS input_tokens, "
            "SUM(completion_tokens) AS output_tokens FROM llm_call GROUP BY role"
        )
        return {row["role"]: {key: row[key] for key in ("calls", "input_tokens", "output_tokens")} for row in rows}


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
