"""Paired rule-only balance runs using the desktop game's actual settlement engine."""

from __future__ import annotations

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from copy import deepcopy
from itertools import permutations
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from ...platform.rts.persistence import Replay
from ...platform.rts.service import Session
from ...world.rts.scenario import Scenario
from .balance_evidence import TrialEvidence
from .competition import Competition


ASSET_ROTATIONS = {"assets_next": 1, "assets_previous": -1}


def asset_sources(names: tuple[str, ...], variant: str) -> dict[str, str]:
    offset = ASSET_ROTATIONS.get(variant, 0)
    return {name: names[(index + offset) % len(names)] for index, name in enumerate(names)}


def trial_scenario(scenario: Scenario, index: int, variant: str) -> Scenario:
    seed = scenario.seed + index
    draws = Random(seed)
    names = tuple(scenario.factions)
    sides = list(permutations(spec.policy for spec in scenario.factions.values()))
    policies = dict(zip(names, sides[index % len(sides)]))
    placement = index // len(sides) % len(names)
    offset = draws.choice([-1, 0, 0, 1])
    claims = draws.choice([-60, 0, 0, 0, 60])
    sources = asset_sources(names, variant)
    camp_nodes = {scenario.factions[source].home: scenario.factions[target].home
                  for target, source in sources.items()}
    factions = {}
    for name, side in scenario.factions.items():
        source = scenario.factions[sources[name]]
        factions[name] = side.model_copy(update={
            "policy": policies[name], "loaded_grain": source.loaded_grain,
            "stock": {camp_nodes.get(node, node): resources for node, resources in source.stock.items()},
        })
    return scenario.model_copy(update={
        "seed": seed,
        "priority_offset": placement,
        "factions": factions,
        "market": scenario.market.model_copy(update={
            "initial_food": max(0, scenario.market.initial_food + offset),
            "order_seconds": max(300, scenario.market.order_seconds + claims),
        }),
        "edges": {key: road.model_copy(update={"shared": False}) if variant == "dual_lane" else road
                  for key, road in scenario.edges.items()},
    })


def _play_trial(rules: Scenario, variant: str, seasons: int, save: Path | None) -> dict:
    evidence = TrialEvidence({node for node, spec in rules.nodes.items() if spec.contestable})
    with closing(Session(rules, save, after_tick=evidence.observe)) as session:
        initial_stocks = deepcopy(session.game.state.stocks)
        runner = Competition(session)
        books = [runner.complete_season() for _ in range(seasons)]
        result = books[0]
        events = session.game.state.events
        orders = [event for event in events if event.kind == "order.delivered" and event.season == 1]
        totals = Counter()
        first_three = ""
        for event in orders:
            side = event.data["faction"]
            totals[side] += 1
            if not first_three and totals[side] == 3:
                first_three = side
        return {
            "seed": rules.seed, "variant": variant,
            "map_id": rules.map_id, "scoring": "valley" if rules.valley else "assurance" if rules.assurance_enabled else "freight",
            "assignment": {key: side.policy for key, side in rules.factions.items()},
            "asset_sources": asset_sources(tuple(rules.factions), variant),
            "opening_wagon_grain": {key: side.loaded_grain for key, side in rules.factions.items()},
            "priority_offset": rules.priority_offset,
            "food_start": rules.market.initial_food, "claim_window": rules.market.order_seconds,
            "winner": result["winner"], "first_three": first_three, "standings": result["standings"],
            "departures": sum(e.kind == "road.entered" for e in events),
            "waits": Counter(e.data["reason"] for e in events if e.kind == "road.waiting"),
            "contract_paid": sum(e.kind == "agreement.paid" for e in events),
            "project_opened": sorted({e.data["project"] for e in events if e.kind == "project.opened"}),
            "project_adopted": sorted({e.data["project"] for e in events if e.kind == "project.adopted"}),
            "supply_failures": sum(e.kind == "guard.hungry" for e in events),
            "invalid_orders": Counter(e.data["reason"] for e in events if e.kind == "command.rejected"),
            "first_delivery": orders[0].second if orders else None,
            "seasons": [book["winner"] for book in books],
            "passing_lane_pressure": [e.model_dump(exclude={"audience"}) for e in events
                                      if e.kind == "world.transport_pressure" and e.data["reason"] == "busy"],
            "evidence": evidence.settle(session.game.state, initial_stocks),
        }


def balance_trial(scenario: Scenario, index: int, variant: str, seasons: int = 1,
                  trace_dir: Path | None = None) -> dict:
    rules = trial_scenario(scenario, index, variant)
    if trace_dir is None:
        return _play_trial(rules, variant, seasons, None)
    destination = trace_dir / variant / f"seed-{rules.seed}.sqlite"
    if destination.exists():
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".balance-", dir=destination.parent) as directory:
        save = Path(directory) / "trial.sqlite"
        result = _play_trial(rules, variant, seasons, save)
        result["replay"] = Replay.read(save).verify()
        destination.hardlink_to(save)
    return {**result, "trace": str(destination)}


def _worker(item: tuple[Scenario, int, str, int, Path | None]) -> dict:
    return balance_trial(*item)


def summarize(samples: list[dict]) -> dict:
    wins = Counter(row["winner"] for row in samples)
    strategy = Counter(row["assignment"][row["winner"]] for row in samples if row["winner"])
    entrances = Counter(edge for row in samples for score in row["standings"].values() for edge in score["entrances"])
    return {
        "samples": len(samples), "wins": dict(wins), "strategy_wins": dict(strategy),
        "first_season_assisted_orders": sum(len(standing.get("assisted_orders", ())) for row in samples
                                            for standing in row["standings"].values()),
        "no_title_rate": wins[""] / len(samples),
        "first_three_disagrees": sum(row["winner"] != row["first_three"] for row in samples),
        "entrances": dict(entrances), "supply_failures": sum(row["supply_failures"] for row in samples),
        "paid_permits": sum(row["contract_paid"] for row in samples),
        "growth": dict(Counter(project for row in samples for project in row["project_adopted"])),
        "calls_for_tuning": {
            "no_title_rate_above_35_percent": wins[""] / len(samples) > .35,
            "home_win_rate_above_65_percent": any(wins[name] / len(samples) > .65 for name in wins if name),
        },
    }


def _asset_result(row: dict) -> dict:
    return {"asset_sources": row["asset_sources"], "seasons": row["seasons"],
            "first_delivery": row["first_delivery"], "project_adopted": row["project_adopted"],
            "deliveries": {side: score["delivered"] for side, score in row["standings"].items()}}


def run_balance(scenario: Scenario, samples: int, workers: int, *, lanes: bool = False, assets: bool = False,
                seasons: int = 1, seeds: list[int] | None = None, trace_dir: Path | None = None) -> dict:
    if samples < 1 or workers < 1 or seasons < 1:
        raise ValueError("Sample, season and worker counts must be positive")
    variants = ("gdd", "dual_lane") if lanes else ("gdd",)
    if assets:
        variants += tuple(ASSET_ROTATIONS)
    indices = dict.fromkeys(seed - scenario.seed for seed in seeds) if seeds else range(samples)
    jobs = [(scenario, index, variant, seasons, trace_dir) for variant in variants for index in indices]
    if workers == 1:
        results = list(map(_worker, jobs))
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_worker, jobs, chunksize=2))
    grouped = {variant: {"summary": summarize([row for row in results if row["variant"] == variant]),
                         "runs": [row for row in results if row["variant"] == variant]} for variant in variants}
    if lanes:
        independent = {row["seed"]: row for row in grouped["dual_lane"]["runs"]}
        comparisons = []
        for base in grouped["gdd"]["runs"]:
            other = independent[base["seed"]]
            comparisons.append({"seed": base["seed"], "shared_lane_winners": base["seasons"],
                                "dual_lane_winners": other["seasons"], "shared_lane_projects": base["project_adopted"],
                                "dual_lane_projects": other["project_adopted"],
                                "shared_lane_deliveries": sum(row["delivered"] for row in base["standings"].values()),
                                "dual_lane_deliveries": sum(row["delivered"] for row in other["standings"].values())})
        grouped["gdd"]["paired_dual_lane"] = comparisons
    if assets:
        alternatives = {variant: {row["seed"]: _asset_result(row) for row in grouped[variant]["runs"]}
                        for variant in ASSET_ROTATIONS}
        grouped["gdd"]["paired_assets"] = [
            {"seed": base["seed"], "baseline": _asset_result(base),
             "variants": {variant: rows[base["seed"]] for variant, rows in alternatives.items()}}
            for base in grouped["gdd"]["runs"]
        ]
    return grouped
