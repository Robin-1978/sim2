"""Observe autonomous Director reviews in a fresh world without authored Director gaps."""
from __future__ import annotations

import argparse
import json
from contextlib import closing
from pathlib import Path

from sim2.bootstrap.service import create_instance
from sim2.llm.gateway import LLMRouter
from sim2.platform.runtime import Platform
from sim2.agents.director_protocol import parse_director_response
from sim2.simulation.runner import SimulationRunner
from worlds import world_path


class RecordedDirector:
    """Retain its public world briefing and structured response for review."""

    def __init__(self, provider, log):
        self.provider = provider
        self.log = log

    def __getattr__(self, name):
        return getattr(self.provider, name)

    def complete_json(self, *, system, context, tools=None, messages=None):
        from sim2.agents.tool_protocol import parse_tool_batch

        result = self.provider.complete_json(system=system, context=context, tools=tools, messages=messages)
        public = {key: result[key] for key in ("changes", "wait", "_usage") if key in result}
        try:
            public["calls"] = [{"name": name, "arguments": args} for name, args, _ in parse_tool_batch(result, exchange=1)]
        except (TypeError, ValueError, KeyError):
            pass
        _, _, diagnostic = parse_director_response(result, "initial" if tools else "final")
        if diagnostic:
            public["protocol_error"] = diagnostic
        print(json.dumps({"system": system, "context": context, "response": public}, ensure_ascii=False),
              file=self.log, flush=True)
        return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-dir", type=Path, required=True)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--minutes", type=int, default=1440)
    parser.add_argument("--world", default="gate_town")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    path = (args.runtime_dir / "instances" / args.instance / "world.sqlite3" if args.resume
            else create_instance(world_path(args.world), args.instance, args.runtime_dir))
    if not path.is_file():
        parser.error("resume requires an existing instance")
    router = LLMRouter.from_default_config()
    providers = {role: router.new_provider_for_name("remote", role=role)
                 for role in ("director", "god", "story", "agent_decision", "agent_reflection")}
    with closing(Platform(path)) as platform, path.with_name("director-requests.jsonl").open("a") as log:
        repo = platform.store.repositories
        with platform.store.transaction():
            evolution = repo.metadata.get("evolution")
            director = evolution.get("evolution", evolution)["director"]
            director.pop("gaps", None)
            director.update(autonomous_agenda=True, agenda_max_active=8, policy="llm")
            repo.metadata.set("evolution", evolution)
        providers["director"] = RecordedDirector(providers["director"], log)
        runner = SimulationRunner(platform, providers)
        remaining = args.minutes
        while remaining > 0:
            report = runner.run(min(remaining, 480))
            print(json.dumps({"instance": args.instance, "minute": report.end_minute,
                              "llm_errors": report.llm_errors, "rejects": report.rejected_turns,
                              "director_errors": report.director_errors,
                              "issues": [{"id": x["id"], "question": x["question"], "status": x["status"],
                                          "evidence_ids": x["evidence_ids"], "receipt_ids": x.get("receipt_ids", [])}
                                         for x in (repo.metadata.get("director_agenda", {}) or {}).get("issues", {}).values()]},
                             ensure_ascii=False), flush=True)
            if report.stop_reason:
                return 2
            remaining -= min(remaining, 480)
        print(json.dumps(repo.llm.llm_cache_metrics(), ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
