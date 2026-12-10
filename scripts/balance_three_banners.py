"""Run the GDD rule-policy permutations and paired lane or supply comparisons."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from worlds import world_path

from sim2.bridge.rts.balance import run_balance
from sim2.world.rts.scenario import Scenario


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--world", default="three_banners", help="bundled battlefield to compare")
    parser.add_argument("--scoring", choices=("freight", "assurance", "valley"), help="override the world's scoring rule")
    parser.add_argument("--samples", type=int, default=500)
    parser.add_argument("--seed", action="append", type=int, help="repeat to run specific seeds")
    parser.add_argument("--seasons", type=int, default=1)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--compare-lanes", action="store_true")
    parser.add_argument("--compare-assets", action="store_true", help="rotate starting stock and wagon loads between camps")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--trace-dir", type=Path, help="store a verified SQLite replay per seed and variant")
    args = parser.parse_args()
    results = run_balance(Scenario.from_package(world_path(args.world), scoring=args.scoring), args.samples, args.workers,
                          lanes=args.compare_lanes, assets=args.compare_assets, seeds=args.seed, seasons=args.seasons,
                          trace_dir=args.trace_dir)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({variant: item["summary"] for variant, item in results.items()}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
