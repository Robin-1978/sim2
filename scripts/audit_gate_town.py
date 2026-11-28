"""Play a starting route and audit each full day of its single-player economy."""

from __future__ import annotations

import argparse
import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from sim2.api.service import ControlService
from sim2.bootstrap.service import create_instance
from sim2.llm.config import LLMConfig
from sim2.llm.gateway import LLMRouter
from worlds import world_path


ROUTES = {
    "food": ("start_food", "call_meeting", "charter_commons"),
    "freight": ("start_freight", "fund_freight", "hire_hauler", "call_meeting", "charter_trade"),
    "housing": ("start_food", "call_meeting", "charter_housing"),
}
BALANCES = (
    "season_number", "town_charter", "water_stock", "raw_water", "kitchen_meals", "public_food",
    "public_cash", "coop_cash", "grain_stock", "kitchen_grain", "kitchen_fuel", "court_fuel",
    "clinic_medicine", "migration_beds", "shed_ore", "gate_status", "manager_shifts",
)


def audit_day(service: ControlService, providers: dict) -> dict:
    platform = service.platform
    repo = platform.store.repositories
    started = perf_counter()
    report = platform.run(1440, providers=providers)
    if report.end_minute - report.start_minute != 1440:
        raise ValueError(f"Audit stopped at minute {report.end_minute}: {report.stop_reason}")
    world = repo.metadata.world_properties()
    currency = repo.metadata.rules()["currency"]
    accounts = set(currency["accounts"])
    item = currency["item"]
    residents = repo.entities.list_agents()
    cash = sum(world[key] for key in accounts)
    for person in residents:
        cash += person.get("inventory", {}).get(item, 0)
        for hold in person["initial_state"].get("active_action_reservation", []):
            if (hold["scope"] == "world" and hold["key"] in accounts
                    or hold["scope"] == "agent" and hold["key"] == item):
                cash += hold["amount"]
    if cash != currency["opening_total"]:
        raise ValueError(f"World minute {report.end_minute}: cash totaled {cash}")
    low_needs = sum(
        person.get("needs", {}).get("hydration", 100) < 25
        or person.get("needs", {}).get("satiety", 100) < 25
        for person in residents
    )
    events = {
        kind: count for kind, count in report.event_types.items()
        if kind.startswith("town.") or kind in {"story.beat.completed", "entity.created", "definition.registered"}
    }
    platform.store.wait_for_checkpoint()
    with platform.store.read_transaction():
        platform.store.connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    return {
        "minute": report.end_minute, "seconds": round(perf_counter() - started, 2),
        "cash": cash, "low_needs": low_needs, "residents": len(residents),
        "balances": {key: world.get(key) for key in BALANCES}, "events_total": events,
        "model_requests_today": repo.metadata.get("model_request_usage", {}),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--route", choices=ROUTES, default="food")
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--runtime-root", type=Path, help="Keep the audited save in this directory")
    parser.add_argument("--provider", help="Use a configured provider, for example remote. The default is offline BT.")
    args = parser.parse_args()
    if args.days < 1:
        parser.error("--days must be positive")
    providers = {}
    if args.provider:
        router = LLMRouter(LLMConfig.load())
        providers = {role: router.new_provider_for_name(args.provider, role=role)
                     for role in ("agent_decision", "agent_reflection", "director", "god", "story")}

    def play(root: Path) -> None:
        name = f"gate-town-audit-{args.route}"
        with closing(ControlService(create_instance(world_path("gate_town"), name, root))) as service:
            player = "hero"
            service.enter_player(player, "entrepreneur", "旅人")
            for behavior in ROUTES[args.route]:
                result = service.player_act({"player_id": player, "behavior_ref": f"behavior:{behavior}"})
                if result["status"] != "accepted":
                    raise ValueError(f"Could not start {behavior}: {result}")
                service.player_wait(player, minutes=150)
                if service.player_view(player)["last_action_outcome"]["status"] != "completed":
                    raise ValueError(f"Did not complete {behavior}")
            for day in range(1, args.days + 1):
                print(json.dumps({"day": day, **audit_day(service, providers)}, ensure_ascii=False), flush=True)

    if args.runtime_root:
        play(args.runtime_root)
    else:
        with TemporaryDirectory(prefix="gate-town-audit-") as folder:
            play(Path(folder))


if __name__ == "__main__":
    main()
