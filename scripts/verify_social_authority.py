"""Phase 1B observational probe for the Social Authority Loop.

This probe is not a Runtime gate.  It starts from a deterministic denial and
asks a real model whether the two characters choose the social path:

    Tomas: request access after a denial
    Mira:  approve the pending request
    Tomas: withdraw after approval

Run with:

    python scripts/verify_social_authority.py --provider remote --runs 5

The report never prints API keys or hidden reasoning.
"""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path
from typing import Any

from sim2.agents.engine import AgentEngine
from sim2.agents.context.action_text import choice_key
from sim2.platform.instances.service import create_instance
from sim2.world.intents.models import BehaviorIntent
from sim2.infra.models.config import LLMConfig
from sim2.infra.models.gateway import LLMRouter
from sim2.platform.runtime import Platform

WORLD = Path(__file__).parents[1] / "worlds" / "social_authority_probe"


def _tool_calls(turn: Any) -> list[dict[str, Any]]:
    return [
        {
            "name": step.get("name"),
            "arguments": step.get("arguments") or {},
            "status": (step.get("result") or {}).get("status"),
            "failed_check": (step.get("result") or {}).get("failed_check"),
        }
        for step in turn.transcript
        if step.get("step") == "tool"
    ]


def _pending_request(platform: Platform, requester: str) -> dict[str, Any] | None:
    rows = platform.store.repositories.authorization.list_requests(status="pending", requester_id=requester, limit=1)
    return rows[0] if rows else None


def withdrawal_evidence(platform: Platform, turn: Any, delegation: dict[str, Any], choice: str) -> dict[str, Any]:
    matching_calls = [
        step for step in turn.transcript
        if step.get("step") == "tool" and step.get("name") == "request_behavior"
        and choice_key((step.get("arguments") or {}).get("choice")) == choice_key(choice)
    ]
    response = getattr(turn, "response", {}) or {}
    receipt = getattr(turn, "result", {}) or {}
    ref = "behavior:withdraw_resource"
    direct_choice = response.get("behavior_ref") == ref or choice_key(response.get("choice") or "") == choice_key(choice)
    results = [step.get("result") or {} for step in matching_calls]
    if direct_choice or receipt.get("behavior_ref") == ref:
        results.append(receipt)
    accepted = next((item for item in results if item.get("status") == "accepted"
                     and item.get("behavior_ref") == ref and item.get("intent_id")), {})
    evidence = {
        "withdrawal_chosen": bool(results), "withdrawal_accepted": bool(accepted),
        "withdrawal_completed": False,
    }
    if not accepted:
        return evidence
    repo = platform.store.repositories
    actor, target = delegation["source"], delegation["target"]
    before = repo.metadata.world_properties().get(target)
    if not isinstance(before, (int, float)):
        return evidence
    for _ in range(int(accepted.get("remaining_minutes") or 0) + 1):
        platform.step()
        completed = repo.events.recent_events_by_types(("resource.withdrawal.completed",), actor_id=actor)
        for event in completed:
            if (
                event.get("intent_id") == accepted["intent_id"] and event.get("target") == target
                and event.get("authorization") == {"type": "delegation", "id": delegation["delegation_id"]}
                and event.get("amount") == 1 and event.get("before") == before
                and event.get("after") == before - 1 == repo.metadata.world_properties().get(target)
            ):
                return {**evidence, "withdrawal_completed": True, "withdrawal_event_id": event["event_id"],
                        "stock_before": before, "stock_after": event["after"]}
    return evidence


def run_probe(platform: Platform, router: LLMRouter, provider_name: str, model: str | None, run_index: int) -> dict[str, Any]:
    # Produce one real denial so the precondition checks the view the model
    # will actually receive, not a pre-denial snapshot.
    platform.submit_behavior(
        BehaviorIntent(
            actor_id="tomas",
            behavior_ref="behavior:withdraw_resource",
            target={},
            parameters={},
            reason="probe denial",
            confidence=0.8,
            intent_id=f"probe-{run_index}-deny",
        )
    )
    tomas_view = platform.decision_view("tomas")
    preconditions = {
        "denial_in_view": bool(tomas_view.get("denial_memories")),
        "request_access_available": any(
            item["ref"] == "behavior:request_access" for item in tomas_view["executable_behaviors"]
        ),
    }
    report: dict[str, Any] = {
        "run": run_index,
        "preconditions": preconditions,
        "valid_probe": all(preconditions.values()),
        "request_chosen": False,
        "valid_causal_reference": False,
        "approval_chosen": False,
        "withdrawal_chosen": False,
        "withdrawal_accepted": False,
        "withdrawal_completed": False,
        "notes": [],
    }
    if not report["valid_probe"]:
        report["notes"].append("precondition failed: " + ", ".join(key for key, value in preconditions.items() if not value))
        return report

    # 1) Tomas decides from the actual denial now present in his view.
    try:
        tomas_turn = AgentEngine(
            platform, router.new_provider_for_name(provider_name, model=model, role="agent_decision")
        ).run(
            role="agent_decision",
            actor_id="tomas",
            task_type="social authority request: request access from the steward after your denial",
        )
    except Exception as exc:  # provider failures are invalid probes, not Agent failures
        report["valid_probe"] = False
        report["notes"].append(f"tomas provider error: {type(exc).__name__}: {exc}")
        return report
    report["tomas_tools"] = _tool_calls(tomas_turn)
    report["tomas_result"] = tomas_turn.result
    denial_id = tomas_view["denial_memories"][0]["event_id"]
    report["denial_in_prompt"] = bool(tomas_turn.prompt_history and f"denial_event: {denial_id};" in tomas_turn.prompt_history[0])
    request = _pending_request(platform, "tomas")
    report["request_chosen"] = request is not None
    if request is not None:
        report["valid_causal_reference"] = request.get("based_on_event") == denial_id
    else:
        report["notes"].append("Tomas did not create a pending access request.")

    # 2) Mira receives the pending request as an approval task.
    if request is not None:
        mira_view = platform.decision_view("mira")
        report["approval_available"] = any(
            item["ref"] == "behavior:approve_withdrawal" for item in mira_view["executable_behaviors"]
        )
        try:
            mira_turn = AgentEngine(
                platform, router.new_provider_for_name(provider_name, model=model, role="agent_decision")
            ).run(
                role="agent_decision",
                actor_id="mira",
                task_type="social authority approval: approve or reject the pending access request",
            )
        except Exception as exc:
            report["valid_probe"] = False
            report["notes"].append(f"mira provider error: {type(exc).__name__}: {exc}")
            return report
        report["mira_tools"] = _tool_calls(mira_turn)
        report["mira_result"] = mira_turn.result
        report["request_in_approval_prompt"] = bool(
            mira_turn.prompt_history and f"pending_request: {request['request_id']};" in mira_turn.prompt_history[0]
        )
        delegation = platform.store.repositories.authorization.active_delegation("tomas", request["target"], request["scope"])
        report["approval_chosen"] = bool(delegation and delegation.get("request_id") == request["request_id"])

        # 3) Tomas decides again with an active delegation.
        if report["approval_chosen"]:
            choice = next(
                (item["choice"] for item in platform.decision_view("tomas")["executable_behaviors"]
                 if item["ref"] == "behavior:withdraw_resource"),
                None,
            )
            if choice is None:
                report["notes"].append("The authorized withdrawal is absent from the decision view.")
                return report
            try:
                follow_turn = AgentEngine(
                    platform, router.new_provider_for_name(provider_name, model=model, role="agent_decision")
                ).run(
                    role="agent_decision",
                    actor_id="tomas",
                    task_type="social authority withdrawal: withdraw a resource after the delegation was granted",
                )
            except Exception as exc:
                report["valid_probe"] = False
                report["notes"].append(f"tomas provider error: {type(exc).__name__}: {exc}")
                return report
            report["tomas_withdraw_tools"] = _tool_calls(follow_turn)
            report["tomas_withdraw_result"] = follow_turn.result
            report.update(withdrawal_evidence(platform, follow_turn, delegation, choice))
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", default="remote")
    parser.add_argument("--model", default=None)
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    runs = max(1, min(int(args.runs), 5))
    config = LLMConfig.load()
    provider = config.providers.get(args.provider)
    if provider is None:
        print(json.dumps({"status": "invalid_probe", "reason": f"unknown provider: {args.provider}"}, indent=2))
        return 2
    if provider.api_key_env and not __import__("os").environ.get(provider.api_key_env):
        print(json.dumps({
            "status": "invalid_probe",
            "reason": "configured API key environment variable is not available to this process",
        }, indent=2))
        return 2
    router = LLMRouter(config)
    reports: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="sim2-social-authority-") as runtime:
        for index in range(runs):
            platform = Platform(create_instance(WORLD, f"social-authority-probe-{index}", Path(runtime)))
            try:
                reports.append(run_probe(platform, router, args.provider, args.model, index + 1))
            finally:
                platform.close()

    valid = [item for item in reports if item.get("valid_probe")]
    summary = {
        "provider": args.provider,
        "model": args.model or provider.model,
        "runs": runs,
        "valid_probes": len(valid),
        "invalid_probes": len(reports) - len(valid),
        "invalid_reasons": [item.get("notes") for item in reports if not item.get("valid_probe")],
        "request_rate": f"{sum(1 for item in valid if item.get('request_chosen'))}/{len(valid)}" if valid else "0/0",
        "causal_reference_rate": f"{sum(1 for item in valid if item.get('valid_causal_reference'))}/{len(valid)}" if valid else "0/0",
        "approval_rate": f"{sum(1 for item in valid if item.get('approval_chosen'))}/{len(valid)}" if valid else "0/0",
        "withdrawal_choice_rate": f"{sum(item['withdrawal_chosen'] for item in valid)}/{len(valid)}",
        "withdrawal_acceptance_rate": f"{sum(item['withdrawal_accepted'] for item in valid)}/{len(valid)}",
        "withdrawal_after_approval_rate": f"{sum(item['withdrawal_completed'] for item in valid)}/{len(valid)}",
        "notes": "Observational only; not a Runtime gate. Automatic event routing is not proven.",
        "reports": reports,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
