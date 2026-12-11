"""Play paired whole campaigns and measure actual cargo entrances and settlement awards."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import closing
from pathlib import Path

from sim2.bridge.rts.balance import trial_scenario
from sim2.bridge.rts.competition import Competition
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.world.rts.scenario import Scenario
from worlds import world_path


WORLDS = ("three_banners", "three_banners_reed_delta", "three_banners_red_pass", "three_banners_tea_pass")


def responses(events) -> list[dict]:
    # Link the first changed order from the affected side after a public disruption.
    # Temporal association is recorded separately from the model's stated reason.
    pending, results = {}, []
    for event in events:
        if event.kind in {"site.contested", "works.worn", "guard.hungry"}:
            pending[event.id] = event
        elif event.kind == "command.accepted" and event.data.get("replaces"):
            for receipt, problem in list(pending.items()):
                if event.second - problem.second > 240:
                    del pending[receipt]
                elif not problem.audience or event.data["faction"] in problem.audience:
                    results.append({"issue": receipt, "kind": problem.kind, "command": event.id,
                                    "faction": event.data["faction"], "action": event.data["action"],
                                    "replaces": event.data["replaces"], "delay": event.second - problem.second})
                    del pending[receipt]
    return results


def play(item: tuple[str, str, int | None, int, int | None, Path | None]) -> dict:
    world, mode, index, seasons, seed, save = item
    scenario = Scenario.from_package(world_path(world), scoring=mode)
    if seed is not None:
        scenario = scenario.model_copy(update={"seed": seed})
    if index is not None:
        scenario = trial_scenario(scenario, index, "base")
    if save and save.exists():
        raise FileExistsError(save)
    best_holds = Counter()

    def record_holds(state) -> None:
        for side, row in state.valley["defense"].items():
            for node, pair in row["pairs"].items():
                key = (side, node)
                best_holds[key] = max(best_holds[key], pair["seconds"])

    with closing(Session(scenario, save, after_tick=record_holds if mode == "valley" else None)) as session:
        runner = Competition(session)
        rows = []
        for _ in range(seasons):
            best_holds.clear()
            start = len(session.game.state.events)
            book = runner.complete_season()
            events = session.game.state.events[start:]
            deliveries = [e.data for e in events if e.kind == "order.delivered"]
            rows.append({
                "season": book["season"], "winner": book["winner"], "honors": book.get("honors", {}),
                "honor_reasons": book.get("honor_reasons", {}),
                "campaign": book["campaign"],
                "entrances": dict(Counter(e["entrance"] or "mixed" for e in deliveries)),
                "deliveries": dict(Counter(e["faction"] for e in deliveries)),
                "peak_simultaneous_hold": [{"faction": side, "post": post, "seconds": seconds}
                                           for (side, post), seconds in best_holds.items() if seconds],
                "works": book.get("works_result", {}),
                "responses": responses(events),
                "valley_events": [dict(id=e.id, second=e.second, kind=e.kind, data=e.data) for e in events
                                  if (e.kind.startswith(("valley.", "works.", "defense.")) or e.kind == "site.contested")
                                  and not e.audience],
                "replacements": sum(e.kind == "command.accepted" and bool(e.data.get("replaces"))
                                    for e in events),
            })
    result = {"world": world, "mode": mode, "assignment_index": index, "seed": scenario.seed,
              "priority_offset": scenario.priority_offset,
              "policies": {f: s.policy for f, s in scenario.factions.items()}, "seasons": rows}
    if save:
        result.update(trace=str(save), replay=Replay.read(save).verify())
    return result


def summarize(rows: list[dict]) -> dict:
    result = {}
    for mode in sorted({row["mode"] for row in rows}):
        selected = [row for row in rows if row["mode"] == mode]
        defaults = [row for row in selected if row["assignment_index"] is None]
        counts, per_map = Counter(), {}
        for row in defaults:
            entries = Counter()
            for book in row["seasons"][6:12]:
                entries.update(book["entrances"])
            counts.update(entries)
            total = entries.total()
            per_map.setdefault(row["world"], []).append({"seed": row["seed"], "entrances": dict(entries),
                                                        "largest_share": max(entries.values(), default=0) / max(1, total)})
        independent = []
        winners, winning_honors = Counter(), Counter()
        for row in selected:
            for end in range(3, len(row["seasons"]) + 1, 3):
                books = row["seasons"][end - 3:end]
                champions = books[-1]["campaign"]
                if len(champions) != 1:
                    continue
                side = champions[0]
                winners[(row["world"], side)] += 1
                titles = Counter(k for b in books for k, v in b["honors"].items() if v == side)
                if titles:
                    winning_honors[(row["world"], "+".join(sorted(titles)))] += 1
                if len(titles) == 1 and not any(b["deliveries"].get(side, 0) for b in books):
                    independent.append({"world": row["world"], "index": row["assignment_index"],
                                        "seed": row["seed"], "edition": end // 3, "faction": side,
                                        "route": next(iter(titles))})
        awards, awarded_to, vacant, tied = Counter(), Counter(), Counter(), Counter()
        ties = 0
        for row in selected:
            for book in row["seasons"]:
                for route, side in (book["honors"] or {"commerce": book["winner"]}).items():
                    if side:
                        awards[(row["world"], route)] += 1
                        awarded_to[(row["world"], route, side)] += 1
                    else:
                        vacant[(row["world"], route)] += 1
                        if book.get("honor_reasons", {}).get(route) == "tied_rank":
                            tied[(row["world"], route)] += 1
                ties += len(book["campaign"]) > 1
        result[mode] = {"campaign_ties": ties,
                        "season_awards": {f"{w}/{k}": v for (w, k), v in awards.items()},
                        "season_awards_by_faction": {f"{w}/{k}/{s}": v for (w, k, s), v in awarded_to.items()},
                        "campaign_winners_by_faction": {f"{w}/{s}": v for (w, s), v in winners.items()},
                        "campaign_winners_by_honors": {f"{w}/{k}": v for (w, k), v in winning_honors.items()},
                        "vacant_awards": {f"{w}/{k}": v for (w, k), v in vacant.items()},
                        "tied_awards": {f"{w}/{k}": v for (w, k), v in tied.items()},
                        "runs": len(selected), "late_by_map": per_map, "late_entrances": dict(counts),
                        "late_total": counts.total(), "late_max_share": max(counts.values(), default=0) / max(1, counts.total()),
                        "independent_zero_freight_champions": independent}
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["valley", "assurance"], action="append")
    parser.add_argument("--world", choices=WORLDS, action="append")
    parser.add_argument("--set", choices=["paired", "default", "all"], default="all")
    indices = parser.add_mutually_exclusive_group()
    indices.add_argument("--index", type=int, action="append", help="paired assignment index, repeat to select several")
    indices.add_argument("--index-range", type=int, nargs=2, metavar=("FIRST", "LAST"),
                         help="inclusive range of paired assignment indices (default 0–17)")
    parser.add_argument("--seed", type=int, action="append", help="override default map seeds in the 12-season set")
    parser.add_argument("--rows-dir", type=Path, help="write each completed trial immediately")
    parser.add_argument("--workers", default=4, type=int)
    parser.add_argument("--trace-dir", type=Path, help="store and verify fresh SQLite saves")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    paired_indices = args.index or range(18)
    if args.index_range:
        first, last = args.index_range
        if first < 0 or first > last:
            parser.error("--index-range requires 0 <= FIRST <= LAST")
        paired_indices = range(first, last + 1)
    jobs = []
    if args.trace_dir:
        args.trace_dir.mkdir(parents=True, exist_ok=True)
    for world in args.world or WORLDS:
        for mode in args.mode or ("assurance", "valley"):
            variants = []
            if args.set in {"default", "all"}:
                variants.extend((None, 12, seed) for seed in args.seed or [None])
            if args.set in {"paired", "all"}:
                variants.extend((i, 3, None) for i in paired_indices)
            for index, seasons, seed in variants:
                name = f"{world}-{mode}-{index}-{seed}.sqlite"
                jobs.append((world, mode, index, seasons, seed, args.trace_dir / name if args.trace_dir else None))
    results = []
    if args.rows_dir:
        args.rows_dir.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(args.workers) as workers:
        futures = {workers.submit(play, job): job for job in jobs}
        for future in as_completed(futures):
            result = future.result()
            if args.rows_dir:
                world, mode, index, seasons, seed, _ = futures[future]
                name = f"{world}-{mode}-{index}-{seasons}-{seed}.json"
                (args.rows_dir / name).write_text(json.dumps(result, ensure_ascii=False) + "\n", encoding="utf-8")
            results.append(result)
    results.sort(key=lambda r: (r["world"], r["mode"], r["seed"], r["assignment_index"] is not None))
    report = {"summary": summarize(results), "runs": results}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
