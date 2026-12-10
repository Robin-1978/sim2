"""Fork a free campaign opening and change one faction's standing assignment."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from contextlib import closing
from pathlib import Path

from sim2.bridge.rts.balance import trial_scenario
from sim2.bridge.rts.competition import Competition
from sim2.bridge.rts.rules import RulesCommander
from sim2.platform.rts.persistence import Replay
from sim2.platform.rts.service import Session
from sim2.world.rts.scenario import Scenario
from worlds import world_path


class AlternativeOrders(RulesCommander):
    def __init__(self, route: str, champion: str, carrier: str):
        self.route = route
        self.champion = champion
        self.carrier = carrier
        self.changes = []

    def propose(self, view: dict, preview) -> list[dict]:
        drafts = super().propose(view, preview)
        for draft in drafts:
            key, params = draft["object_id"], draft["parameters"]
            if self.route == "defense":
                if (view["faction"] == self.champion and key == f"{self.champion}:guard:2"
                        and draft["action"] == "guard" and params["target"] != view["valley"]["main_post"]):
                    # Assign the reserve to reinforce the main instead of occupying a second point.
                    self.changes.append({"second": view["world_second"], "object": key,
                                         "instead_of": params["target"], "target": view["valley"]["main_post"]})
                    params["target"] = view["valley"]["main_post"]
            elif view["faction"] == self.carrier and draft["action"] == "claim" and params["route"]:
                facilities = view["valley"]["works"]["facilities"]
                signed = {f["edge"] for f in facilities if f["steward"] == self.champion and f["eligible"]}
                if params["route"][-1] not in signed:
                    continue
                quotes = [preview(key, view["market"]["node"], True, f["edge"], "") for f in facilities
                          if f["open"] and f["edge"] not in signed]
                usable = [q for q in quotes if q["reachable"] and q["route"] and q["finish"] <= q["deadline"]]
                if usable:
                    best = min(usable, key=lambda q: q["finish"])
                    self.changes.append({"second": view["world_second"], "object": key,
                                         "instead_of": params["route"], "route": best["route"]})
                    params["route"] = best["route"]
                    params["return_route"] = best["return_route"]
        return drafts


def run(scenario: Scenario, path: Path, policy: AlternativeOrders | None) -> dict:
    with closing(Session(scenario, path)) as session:
        runner = Competition(session)
        if policy:
            runner.rules = policy
        books = [runner.complete_season() for _ in range(scenario.campaign_seasons)]
        deliveries = Counter(e.data["faction"] for e in session.game.state.events if e.kind == "order.delivered")
        seasons = [{"honors": b["honors"], "honor_receipts": b["honor_receipts"], "campaign": b["campaign"]}
                   for b in books]
    return {"replay": Replay.read(path).verify(), "save": str(path), "seasons": seasons,
            "deliveries": dict(deliveries), "changed_orders": policy.changes if policy else []}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--world", required=True)
    parser.add_argument("--index", type=int, required=True)
    parser.add_argument("--route", choices=("defense", "works"), required=True)
    parser.add_argument("--champion", required=True)
    parser.add_argument("--carrier", help="rival choosing an alternative entrance for the works branch")
    parser.add_argument("--directory", required=True, type=Path)
    args = parser.parse_args()
    if args.route == "works" and not args.carrier:
        parser.error("--carrier is required for the works branch")
    args.directory.mkdir(parents=True, exist_ok=True)
    scenario = trial_scenario(Scenario.from_package(world_path(args.world), scoring="valley"), args.index, "base")
    base, original, alternate = [args.directory / f"{name}.sqlite" for name in ("opening", "free", "changed")]
    if any(p.exists() for p in (base, original, alternate)):
        raise FileExistsError("Use a fresh output directory")
    with closing(Session(scenario, base)) as session:
        session.save_copy(original)
        session.save_copy(alternate)
    policy = AlternativeOrders(args.route, args.champion, args.carrier or "")
    a, b = run(scenario, original, None), run(scenario, alternate, policy)
    result = {"world": args.world, "index": args.index, "seed": scenario.seed, "opening": str(base), "free": a, "changed": b}
    (args.directory / "report.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    won = a["seasons"][-1]["campaign"] == [args.champion]
    exclusive = {k for season in a["seasons"] for k, v in season["honors"].items() if v == args.champion} == {args.route}
    lost = args.champion not in b["seasons"][-1]["campaign"]
    print(json.dumps({"original_champion": a["seasons"][-1]["campaign"], "changed": b["seasons"][-1]["campaign"],
                      "deliveries": a["deliveries"], "changed_assignments": len(policy.changes)}))
    if not (won and exclusive and not a["deliveries"].get(args.champion) and lost and policy.changes):
        raise SystemExit("Independent victory or causal branch missing; report preserved.")


if __name__ == "__main__":
    main()
