"""Verify the diverted-river evolution chain with configured remote models.

The probe uses the normal Platform scheduler and configured role providers. It
does not inject events, stage instructions, or decisions. The JSON report keeps
call metadata and persisted evidence IDs, but no prompts, responses, reasoning,
URLs, or credentials.

Example:

    bash -ic 'python scripts/verify_diverted_river_evolution.py --minutes 720'
"""
from __future__ import annotations

import argparse
import json
import os
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sim2.bridge.simulation.runner import run_simulation
from sim2.api.service import ControlService
from sim2.infra.models.config import LLMConfig
from sim2.infra.models.gateway import LLMRouter
from sim2.platform.instances.service import create_instance
from sim2.platform.runtime import Platform
from sim2.world.evolution.agent_roles import runtime_provider_roles
from worlds import world_path


FAILED_MODEL_STATUSES = ("llm_error", "model_request_budget")
EXPRESSION_PREFIXES = ("context.", "actor.", "world.", "reserved.")


def runtime_providers(platform: Platform, router: LLMRouter, provider_name: str | None = None) -> dict[str, Any]:
    """Use the same registered model roles as the normal runtime."""

    metadata = platform.store.repositories.metadata.get("evolution", {}) or {}
    return {
        role: (router.new_provider_for_name(provider_name, role=role) if provider_name else router.provider_for_role(role))
        for role in runtime_provider_roles(metadata)
    }


def ledger_total(platform: Platform) -> int:
    repo = platform.store.repositories
    currency = repo.metadata.get("rules")["currency"]
    accounts = set(currency["accounts"])
    item = currency["item"]
    world = repo.metadata.world_properties()
    total = sum(world[key] for key in accounts)
    for actor in repo.entities.list_agents():
        total += actor.get("inventory", {}).get(item, 0)
        for row in actor.get("initial_state", {}).get("active_action_reservation", []):
            allowed = accounts if row["scope"] == "world" else {item}
            if row["key"] in allowed:
                total += row["amount"]
    return total


def event_rows(platform: Platform, event_types: list[str], *, limit: int = 10000) -> list[dict[str, Any]]:
    return platform.store.repositories.events.recent_events_by_types(
        event_types, oldest_first=True, limit=limit,
    )


def generated_receipt_rows(
    platform: Platform, generated_action_ids: set[str], *, limit: int = 10000,
) -> list[dict[str, Any]]:
    """Find batch facts emitted by generated Actions without assuming an event name."""

    rows = platform.store.repositories.events.recent_events(limit=limit)
    return [
        row for row in reversed(rows)
        if str(row.get("action_id") or "") in generated_action_ids
        and ("delivered" in row or "paid" in row)
    ]


def unresolved_expression_paths(value: Any, prefix: str = "") -> list[str]:
    """Find configured expression text accidentally persisted as event output."""

    if isinstance(value, str):
        return [prefix] if value.startswith(EXPRESSION_PREFIXES) else []
    if isinstance(value, dict):
        paths = []
        for key, item in value.items():
            child = f"{prefix}.{key}" if prefix else str(key)
            paths.extend(unresolved_expression_paths(item, child))
        return paths
    if isinstance(value, list):
        paths = []
        for index, item in enumerate(value):
            child = f"{prefix}[{index}]" if prefix else f"[{index}]"
            paths.extend(unresolved_expression_paths(item, child))
        return paths
    return []


def model_usage(platform: Platform) -> dict[str, Any]:
    rows = platform.store.connection.execute(
        "SELECT role,status,task_type,COUNT(*) AS calls FROM llm_call "
        "GROUP BY role,status,task_type ORDER BY role,status,task_type"
    )
    calls: dict[str, dict[str, dict[str, int]]] = {}
    for row in rows:
        calls.setdefault(str(row["role"]), {}).setdefault(str(row["status"]), {})[str(row["task_type"])] = int(row["calls"])
    failures = []
    for row in platform.store.connection.execute(
        "SELECT call_id,role,task_type,world_minute,status,response_json FROM llm_call "
        "WHERE status IN (?,?) ORDER BY call_id",
        FAILED_MODEL_STATUSES,
    ):
        try:
            payload = json.loads(row["response_json"] or "{}")
        except (TypeError, ValueError):
            payload = {}
        message = str(payload.get("error") or payload.get("message") or "")
        error_kind = (
            "missing_api_key"
            if "Required API key environment variable is not set" in message
            else "provider_error"
        )
        failures.append({
            "call_id": int(row["call_id"]),
            "role": str(row["role"]),
            "task_type": str(row["task_type"]),
            "world_minute": int(row["world_minute"]),
            "status": str(row["status"]),
            "error_kind": error_kind,
        })
    return {
        "calls": calls,
        "failures": failures,
        "cache": platform.store.repositories.llm.llm_cache_metrics(),
    }


def evidence(platform: Platform) -> dict[str, Any]:
    repo = platform.store.repositories
    evolution = repo.metadata.get("evolution", {}) or {}
    evolution = evolution.get("evolution", evolution) if isinstance(evolution, dict) else {}
    director_config = evolution.get("director", {}) if isinstance(evolution, dict) else {}
    current_plan = repo.metadata.get("season_plan", {}) or {}
    completed_plan = repo.metadata.get("last_completed_season_plan", {}) or {}
    plan_history = repo.metadata.get("season_plan_history", {}) or {}
    registrations = event_rows(platform, [
        "definition.registered", "entity.created", "institution.activated", "world.change.relationship",
        "world.change.faction", "world.change.rule", "world.change.route", "world.change.world_property",
    ])
    registration_summary = [{
        "event_id": row["event_id"],
        "world_minute": row["world_minute"],
        "event_type": row["event_type"],
        "definition_type": row.get("definition_type"),
        "definition_id": row.get("definition_id"),
        "entity_id": row.get("entity_id"),
        "entity_type": row.get("entity_type"),
        "name": row.get("name") or row.get("summary"),
    } for row in registrations]
    generated_ids = {
        str(row["definition_id"])
        for row in registrations
        if row["event_type"] == "definition.registered" and row.get("definition_id")
    }
    npc_ids = {
        str(row["id"])
        for row in repo.entities.list_agents()
        if str(row.get("role") or "") != "player"
    }
    uses = []
    for row in event_rows(platform, ["behavior.completed"]):
        if str(row.get("behavior_id")) in generated_ids and str(row.get("actor_id")) in npc_ids:
            uses.append({
                "event_id": row["event_id"],
                "world_minute": row["world_minute"],
                "actor_id": row["actor_id"],
                "behavior_id": row["behavior_id"],
            })
    source_events = event_rows(platform, [
        "river.supply.claim_opened", "river.supply.claim_resolved", "river.supply.claim_expired",
        "river.delivery.settled", "river.warehouse.received", "river.warehouse.restocked",
        "river.warehouse.dispatched", "river.retail.settled", "river.market.shortage",
    ])
    settlements = [row for row in source_events if row["event_type"] == "river.delivery.settled"]
    generated_action_ids = {
        str(row["definition_id"])
        for row in registrations
        if row["event_type"] == "definition.registered"
        and row.get("definition_type") == "action"
        and row.get("definition_id")
    }
    generated_receipts = []
    for row in generated_receipt_rows(platform, generated_action_ids):
        prior = [
            settlement for settlement in settlements
            if int(settlement["event_id"]) < int(row["event_id"])
        ]
        latest = prior[-1] if prior else None
        expected_delivered = latest.get("delivered") if latest else None
        expected_paid = latest.get("paid") if latest else None
        generated_receipts.append({
            "event_id": row["event_id"],
            "world_minute": row["world_minute"],
            "actor_id": row.get("actor_id"),
            "action_id": row.get("action_id"),
            "delivered": row.get("delivered"),
            "paid": row.get("paid"),
            "expected_delivered": expected_delivered,
            "expected_paid": expected_paid,
            "matches_batch_fact": (
                expected_delivered is not None
                and row.get("delivered") == expected_delivered
                and row.get("paid") == expected_paid
            ),
            "unresolved_expressions": unresolved_expression_paths(row),
        })
    story = event_rows(platform, ["story.beat.activated", "story.beat.completed"])
    return {
        "world_minute": int(repo.metadata.get("world_minute", 0)),
        "world": {
            key: repo.metadata.world_properties().get(key)
            for key in (
                "west_grain", "east_grain", "grower_goods", "ropeworks_goods",
                "warehouse_a_stock", "warehouse_b_stock", "supply_claim_open",
                "supply_claim_resolved", "supply_claim_remaining", "market_confidence",
                "last_delivery_units", "last_delivery_paid",
                "retail_units", "missed_sales", "unfunded_sales",
            )
        },
        "ledger": ledger_total(platform),
        "director": {
            "cadence_minutes": int((director_config or {}).get("cadence_minutes", 0) or 0),
            "current_plan": current_plan,
            "last_completed_plan": completed_plan,
            "plan_history": plan_history,
        },
        "registrations": registration_summary,
        "generated_behavior_uses": uses,
        "generated_receipts": generated_receipts,
        "source_events": [{
            "event_id": row["event_id"],
            "world_minute": row["world_minute"],
            "event_type": row["event_type"],
            "actor_id": row.get("actor_id"),
            "units": row.get("units"),
            "delivered": row.get("delivered"),
            "owner_id": row.get("owner_id"),
        } for row in source_events],
        "story": [{
            "event_id": row["event_id"],
            "world_minute": row["world_minute"],
            "event_type": row["event_type"],
            "beat_id": row.get("beat_id"),
            "direction_id": row.get("direction_id"),
            "evidence_ids": row.get("evidence_ids") or row.get("source_event_ids") or [],
            "summary": row.get("summary"),
        } for row in story],
        "model_usage": model_usage(platform),
    }


def flags(report: dict[str, Any]) -> list[str]:
    source_types = {row["event_type"] for row in report["source_events"]}
    flags = []
    cadence = int(report["director"].get("cadence_minutes", 0) or 0)
    minute = int(report.get("world_minute", cadence) or 0)
    if (not cadence or minute >= cadence) and not (
        report["director"]["last_completed_plan"] or report["director"]["plan_history"]
    ):
        flags.append("no_director_plan")
    model_statuses = {
        status
        for statuses in report["model_usage"]["calls"].values()
        for status in statuses
    }
    if "llm_error" in model_statuses:
        flags.append("model_call_error")
    if "model_request_budget" in model_statuses:
        flags.append("model_request_budget_downgrade")
    resolved_claims = sorted(
        int(row["event_id"])
        for row in report["source_events"]
        if row["event_type"] == "river.supply.claim_resolved"
    )
    required_source_event_id = resolved_claims[1] if len(resolved_claims) >= 2 else None
    structural = [
        row for row in report["registrations"]
        if row.get("definition_type") in {"action", "behavior"}
        and required_source_event_id is not None
        and int(row.get("event_id") or 0) > required_source_event_id
    ]
    if required_source_event_id is None or not structural:
        flags.append("no_structural_growth")
    generated_uses_after_source = [
        row for row in report["generated_behavior_uses"]
        if required_source_event_id is not None
        and int(row.get("event_id") or 0) > required_source_event_id
    ]
    if structural and not generated_uses_after_source:
        flags.append("generated_content_not_used")
    if any(row.get("unresolved_expressions") for row in report.get("generated_receipts", [])):
        flags.append("unresolved_public_event_expression")
    if any(row.get("matches_batch_fact") is False for row in report.get("generated_receipts", [])):
        flags.append("generated_receipt_not_batch_fact")
    if not report["story"]:
        flags.append("no_story_beat")
    if not ({"river.delivery.settled", "river.warehouse.restocked"} & source_types):
        flags.append("no_verified_supply_receipt")
    if report["ledger"] != 950:
        flags.append("ledger_not_conserved")
    return flags


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minutes", type=int, default=1680)
    parser.add_argument("--checkpoint", type=int, default=30)
    parser.add_argument("--provider", help="override the provider for the registered roles")
    parser.add_argument("--runtime-dir", type=Path, default=Path("artifacts/diverted-river-remote"))
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.minutes < 1 or args.checkpoint < 1:
        raise SystemExit("--minutes and --checkpoint must be positive")

    config = LLMConfig.load()
    args.runtime_dir.mkdir(parents=True, exist_ok=True)
    instance_id = "remote-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = args.runtime_dir / "instances" / instance_id / "world.sqlite3"
    if args.resume:
        candidates = sorted((args.runtime_dir / "instances").glob("*/world.sqlite3"))
        if not candidates:
            raise SystemExit("no saved remote run to resume")
        path = candidates[-1]
        instance_id = path.parent.name
    else:
        path = create_instance(world_path("diverted_river"), instance_id, args.runtime_dir)
        with closing(ControlService(path)) as service:
            entered = service.enter_player("hero", "carrier", "归乡人")
            if entered.get("status") != "accepted":
                raise RuntimeError(f"player entry failed: {entered}")

    router = LLMRouter(config)
    with closing(Platform(path)) as platform:
        providers = runtime_providers(platform, router, args.provider)
    missing = {role: env for role, provider in providers.items()
               if (env := provider.config.api_key_env) and not os.environ.get(env)}
    if missing:
        required = ", ".join(f"{role}={env}" for role, env in sorted(missing.items()))
        raise SystemExit(f"Model credentials are unavailable for configured roles: {required}")
    while True:
        with closing(Platform(path)) as platform:
            meta = platform.store.repositories.metadata
            if meta.get("world_id") != "diverted_river":
                raise RuntimeError(f"unexpected world at {path}")
            current = int(meta.get("world_minute", 0))
            if current >= args.minutes:
                break
            report = run_simulation(platform, min(args.checkpoint, args.minutes - current), providers=providers)
            end = int(meta.get("world_minute", 0))
            print(f"{current} -> {end}", flush=True)
            if report.stop_reason or end <= current:
                raise RuntimeError(f"run stopped at {end}: {report.stop_reason}")

    with closing(Platform(path)) as platform:
        result = evidence(platform)
    result.update({
        "instance_id": instance_id,
        "database": str(path),
        "flags": flags(result),
        "providers": {role: provider.config.name for role, provider in providers.items()},
        "models": {role: provider.config.model for role, provider in providers.items()},
    })
    output = args.output or args.runtime_dir / "report.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(output)
    print(json.dumps({"output": str(output), "flags": result["flags"], "minute": result["world_minute"],
                      "director_plans": len(result["director"]["plan_history"]), "story_beats": len(result["story"]),
                      "ledger": result["ledger"]}, ensure_ascii=False))
    return 2 if result["flags"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
