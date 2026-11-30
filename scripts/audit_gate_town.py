"""Play a starting route and audit each full day of its single-player economy."""

from __future__ import annotations

import argparse
import json
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from sim2.api.service import ControlService
from sim2.bootstrap.service import create_instance
from sim2.llm.config import LLMConfig
from sim2.llm.gateway import LLMRouter
from sim2.simulation.runner import SimulationRunner
from worlds import world_path


ROUTES = {
    "food": ("start_food", "call_meeting", "charter_commons"),
    "freight": ("start_freight", "fund_freight", "hire_hauler", "call_meeting", "charter_trade"),
    "housing": ("start_food", "call_meeting", "charter_housing"),
}
BALANCES = (
    "season_number", "town_charter", "water_stock", "raw_water", "kitchen_meals", "public_food",
    "public_cash", "coop_cash", "kitchen_cash", "grain_stock", "kitchen_grain", "kitchen_fuel", "court_fuel",
    "clinic_medicine", "migration_beds", "shed_ore", "gate_status", "manager_shifts",
    "bay_cash", "bay_ore", "bay_tools", "reed_cash", "reed_tools", "relief_cash",
    "plot_funds", "plot_meals", "plot_medicine", "plot_stage", "cistern_raw",
)


def audit_cash(world: dict, people: list[dict], currency: dict, minute: int) -> float:
    accounts = set(currency["accounts"])
    item = currency["item"]
    cash = sum(world[key] for key in accounts)
    for person in people:
        cash += person.get("inventory", {}).get(item, 0)
        state = person["initial_state"]
        holds = list(state.get("active_action_reservation") or [])
        for entry in (state.get("active_parallel_actions") or {}).values():
            if entry["remaining"] > 0:
                holds.extend(entry.get("reservation") or [])
        for hold in holds:
            if (hold["scope"] == "world" and hold["key"] in accounts
                    or hold["scope"] == "agent" and hold["key"] == item):
                cash += hold["amount"]
    if cash != currency["opening_total"]:
        raise ValueError(f"World minute {minute}: cash totaled {cash}")
    return cash


@dataclass
class ResidentSamples:
    population_minutes: int = 0
    fed_minutes: int = 0
    hydrated_minutes: int = 0
    covered_minutes: int = 0
    shortfalls: dict[str, dict[str, int]] = field(default_factory=dict)

    def observe(self, residents: list[dict], interval: int, coin: str, *, meal_price: float, water_price: float) -> None:
        for person in residents:
            needs = person.get("needs", {})
            fed = needs.get("satiety", 100) >= 25
            hydrated = needs.get("hydration", 100) >= 25
            self.population_minutes += interval
            self.fed_minutes += interval if fed else 0
            self.hydrated_minutes += interval if hydrated else 0
            self.covered_minutes += interval if fed and hydrated else 0
            inventory = person.get("inventory", {})
            cash = inventory.get(coin, 0)
            conditions = {
                "low_satiety": not fed,
                "low_hydration": not hydrated,
                "empty_purse": cash <= 0,
                "cannot_buy_needed_meal": not fed and not inventory.get("meal") and cash < meal_price,
                "cannot_buy_needed_water": not hydrated and not inventory.get("water") and cash < water_price,
            }
            for condition, applies in conditions.items():
                if applies:
                    person_minutes = self.shortfalls.setdefault(person["id"], {})
                    person_minutes[condition] = person_minutes.get(condition, 0) + interval

    def report(self) -> dict:
        total = max(1, self.population_minutes)
        return {
            "sampled_resident_minutes": self.population_minutes,
            "sampled_npc_food_coverage": round(self.fed_minutes / total, 4),
            "sampled_npc_water_coverage": round(self.hydrated_minutes / total, 4),
            "sampled_npc_food_water_coverage": round(self.covered_minutes / total, 4),
            "sampled_shortfall_minutes_by_resident": self.shortfalls,
        }


def audit_period(runner: SimulationRunner, minutes: int) -> dict:
    platform = runner.platform
    repo = platform.store.repositories
    started = perf_counter()
    event_before = repo.events.event_type_counts()
    start = platform.status()["world_minute"]
    first_event_cursor = repo.events.latest_event_id()
    samples = ResidentSamples()
    minimum_stocks: dict[str, float] = {}
    currency = repo.metadata.rules()["currency"]
    for offset in range(0, minutes, 60):
        interval = min(60, minutes - offset)
        report = runner.run(interval)
        if report.end_minute - report.start_minute != interval:
            raise ValueError(f"Audit stopped at minute {report.end_minute}: {report.stop_reason}")
        world = repo.metadata.world_properties()
        people = repo.entities.list_agents()
        cash = audit_cash(world, people, currency, report.end_minute)
        residents = [person for person in people if person.get("role") != "player"]
        samples.observe(residents, interval, currency["item"],
                        meal_price=world["meal_price"], water_price=world["water_price"])
        for stock in ("kitchen_meals", "public_food", "water_stock", "raw_water"):
            if stock in world:
                minimum_stocks[stock] = min(minimum_stocks.get(stock, world[stock]), world[stock])
    low_needs = [
        person["id"] for person in residents
        if min(person.get("needs", {}).get(need, 100) for need in ("hydration", "satiety")) < 25
    ]
    events = {
        kind: count for kind, count in report.event_types.items()
        if kind.startswith(("town.", "director.")) or kind in {"story.beat.activated", "story.beat.completed", "entity.created", "definition.registered"}
    }
    deltas = {kind: count - event_before.get(kind, 0) for kind, count in events.items() if count > event_before.get(kind, 0)}
    llm_calls = platform.store.connection.execute(
        """SELECT role, status, COUNT(*) AS calls FROM llm_call
           WHERE world_minute>=? AND world_minute<? GROUP BY role,status ORDER BY role,status""",
        (start, report.end_minute),
    ).fetchall()
    health_events = platform.store.connection.execute(
        """SELECT event_id, world_minute, event_type, actor_id FROM event_log
           WHERE event_id > ? AND event_type IN ('agent.incapacitated','agent.recovered')
           ORDER BY event_id""",
        (first_event_cursor,),
    ).fetchall()
    plans = [
        {key: plan[key] for key in ("plan_id", "target_cell", "status", "registration_event_id", "use_event_ids", "outcome_event_id", "closure_reason") if key in plan}
        for plan in (repo.metadata.get("season_plan_history") or {}).values()
        if plan.get("created_minute", 0) >= start or plan.get("completed_minute", 0) >= start
    ]
    platform.store.wait_for_checkpoint()
    with platform.store.read_transaction():
        platform.store.connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    return {
        "minute": report.end_minute, "seconds": round(perf_counter() - started, 2),
        "cash": cash, "low_needs": len(low_needs), "low_need_residents": low_needs, "residents": len(residents),
        "balances": {key: world.get(key) for key in BALANCES},
        "minimum_sampled_stock": minimum_stocks,
        **samples.report(), "health_events": [dict(row) for row in health_events],
        "events_total": events, "events_delta": deltas,
        "director_plans": plans, "model_calls": [dict(row) for row in llm_calls],
        "model_requests_today": repo.metadata.get("model_request_usage", {}),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--route", choices=ROUTES, default="food")
    duration = parser.add_mutually_exclusive_group()
    duration.add_argument("--days", type=int, help="Run a full-day economy audit for this many days")
    duration.add_argument("--minutes", type=int, help="Run a single probe (default: 60 minutes)")
    parser.add_argument("--runtime-root", type=Path, help="Keep the audited save in this directory")
    parser.add_argument("--resume", action="store_true", help="Continue the audited save in --runtime-root")
    parser.add_argument("--provider", help="Use a configured provider, for example remote. The default is offline BT.")
    args = parser.parse_args()
    if args.days is None and args.minutes is None:
        args.minutes = 60
    if args.days is not None and args.days < 1:
        parser.error("--days must be positive")
    if args.minutes is not None and not 1 <= args.minutes < 1440:
        parser.error("--minutes must be between 1 and 1439")
    if args.resume and not args.runtime_root:
        parser.error("--resume requires --runtime-root")
    providers = {}
    if args.provider:
        router = LLMRouter(LLMConfig.load())
        providers = {role: router.new_provider_for_name(args.provider, role=role)
                     for role in ("agent_decision", "agent_reflection", "director", "god", "story")}

    def play(root: Path) -> None:
        name = f"gate-town-audit-{args.route}"
        database = root / "instances" / name / "world.sqlite3"
        if args.resume and not database.is_file():
            raise FileNotFoundError(database)
        if not args.resume:
            database = create_instance(world_path("gate_town"), name, root)
        with closing(ControlService(database)) as service:
            runner = SimulationRunner(service.platform, providers, resolve_interactions=bool(providers.get("agent_decision")))
            if not args.resume:
                player = "hero"
                service.enter_player(player, "entrepreneur", "旅人")
                for behavior in ROUTES[args.route]:
                    if behavior.startswith("charter_"):
                        for _ in range(144):
                            actions = service.player_view(player)["actions"]
                            if any(item["ref"] == f"behavior:{behavior}" for item in actions):
                                break
                            report = runner.run(5)
                            if report.end_minute - report.start_minute < 5:
                                raise ValueError(f"Waiting for {behavior} stopped at {report.end_minute}: {report.stop_reason}")
                        else:
                            raise ValueError(f"No resident endorsement for {behavior} after twelve hours")
                    result = service.player_act({"player_id": player, "behavior_ref": f"behavior:{behavior}"})
                    if result["status"] != "accepted":
                        raise ValueError(f"Could not start {behavior}: {result}")
                    report = runner.run(150, until_actor_idle=player)
                    state = service.platform.store.repositories.entities.get_agent(player)["initial_state"]
                    if state.get("active_bt_instance") or (state.get("last_platform_result") or {}).get("status") != "completed":
                        raise ValueError(f"Did not complete {behavior} at {report.end_minute}: {report.stop_reason or state.get('status')}")
            if args.minutes is not None:
                print(json.dumps({"probe_minutes": args.minutes, **audit_period(runner, args.minutes)}, ensure_ascii=False), flush=True)
                return
            for day in range(1, args.days + 1):
                print(json.dumps({"day": day, **audit_period(runner, 1440)}, ensure_ascii=False), flush=True)

    if args.runtime_root:
        play(args.runtime_root)
    else:
        with TemporaryDirectory(prefix="gate-town-audit-") as folder:
            play(Path(folder))


if __name__ == "__main__":
    main()
