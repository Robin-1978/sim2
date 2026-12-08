"""Probe a declarative role with the configured provider and real Platform runner."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import tempfile

import yaml

from sim2.bridge.simulation.runner import run_simulation
from sim2.platform.instances.service import create_instance
from sim2.platform.runtime import Platform


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", default="remote")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="sim2-role-probe-") as directory:
        work = Path(directory)
        package = work / "world"
        shutil.copytree(root / "worlds" / "three_lanterns_town", package)
        evolution = {
            "agent_roles": {
                "route_clerk": {
                    "objective": "Escalate repeated freight shortfalls and give isolated shortfalls a recheck.",
                    "tasks": {
                        "review_delivery": {
                            "events": ["freight.delivered"],
                            "objective": "Compare this shortfall with the immediately preceding public delivery. Read earlier receipts first.",
                            "completion": "Choose escalation if the previous public delivery was also short. Otherwise choose a recheck.",
                            "inputs": {"source": {"quantity": "integer", "promised": "integer"}},
                            "outputs": {
                                "escalate": {"description": "Register a repeated shortfall."},
                                "recheck": {"description": "Recheck an isolated shortfall."},
                            },
                            "history_limit": 1,
                        },
                    },
                },
            },
        }
        (package / "evolution.yaml").write_text(yaml.safe_dump(evolution), encoding="utf-8")
        world = Platform(create_instance(package, "configured-role-probe", work / "runtime"))
        try:
            older = world.inject_event("freight.delivered", {"quantity": 4, "promised": 7})["event_id"]
            source = world.inject_event("freight.delivered", {"quantity": 5, "promised": 7})["event_id"]
            world.complete_evolution_task(f"role:route_clerk:review_delivery:{older}")
            turns = []
            report = run_simulation(world, 1, provider_name=args.provider, turn_observer=lambda turn, _: turns.append(turn))
            receipt = world.store.repositories.events.recent_events_by_types(["role.result.route_clerk.review_delivery"], limit=1)
            cache = world.store.repositories.llm.llm_cache_metrics()
            result = {
                "configured_sessions": report.configured_sessions,
                "iterations": [turn.iterations for turn in turns],
                "tools": [step["name"] for turn in turns for step in turn.transcript if step.get("step") == "tool"],
                "output_checks": [turn.result.get("failed_check") for turn in turns],
                "input_tokens_est": [metric["request_input_tokens_est"] for turn in turns for metric in turn.context_metrics],
                "snapshot_reused": [metric["cache_snapshot_reused"] for turn in turns for metric in turn.context_metrics],
                "provider_cached_tokens": cache["cached_tokens"] if cache["provider_cache_prompt_tokens"] else None,
                "choice": receipt[0]["choice"] if receipt else None,
                "correct_evidence": bool(receipt and receipt[0]["source_event_id"] == source),
            }
            result["passed"] = result["correct_evidence"] and result["choice"] == "escalate" and "read_role_history" in result["tools"]
            print(json.dumps(result, ensure_ascii=False))
            return 0 if result["passed"] else 1
        finally:
            world.close()


if __name__ == "__main__":
    raise SystemExit(main())
